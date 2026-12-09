"""문서함 조회 및 사이드바 건수."""
from datetime import datetime, timedelta

from sqlalchemy import or_

from ..extensions import db
from ..models import ApprovalLine, Document, Employee, FormTemplate, Notification, ValidationLog

BOXES = {
    "pending": "결재 대기함",
    "progress": "결재 진행함",
    "drafted": "기안함",
    "completed": "결재 완료함",
    "rejected": "반려함",
    "reference": "참조함",
    "temp": "임시보관함",
}


def _my_line_doc_ids(emp_id, line_types=None, statuses=None):
    q = db.session.query(ApprovalLine.document_id).filter(ApprovalLine.approver_id == emp_id)
    if line_types:
        q = q.filter(ApprovalLine.line_type.in_(line_types))
    if statuses:
        q = q.filter(ApprovalLine.status.in_(statuses))
    return q


def box_query(box, employee):
    emp_id = employee.id
    q = Document.query
    if box == "pending":
        q = q.filter(Document.status == Document.IN_PROGRESS,
                     Document.id.in_(_my_line_doc_ids(emp_id, statuses=[ApprovalLine.PENDING])))
    elif box == "progress":
        q = q.filter(or_(
            db.and_(Document.status == Document.IN_PROGRESS, or_(
                Document.drafter_id == emp_id,
                Document.id.in_(_my_line_doc_ids(emp_id, [ApprovalLine.APPROVAL, ApprovalLine.AGREEMENT],
                                                 [ApprovalLine.APPROVED])))),
            db.and_(Document.status == Document.ADMIN_REVIEW, Document.drafter_id == emp_id)))
    elif box == "drafted":
        q = q.filter(Document.drafter_id == emp_id, Document.status != Document.DRAFT)
    elif box == "completed":
        q = q.filter(Document.status == Document.APPROVED, or_(
            Document.drafter_id == emp_id,
            Document.id.in_(_my_line_doc_ids(emp_id, [ApprovalLine.APPROVAL, ApprovalLine.AGREEMENT]))))
    elif box == "rejected":
        q = q.filter(Document.status == Document.REJECTED, or_(
            Document.drafter_id == emp_id,
            Document.id.in_(_my_line_doc_ids(emp_id, statuses=[ApprovalLine.REJECTED]))))
    elif box == "reference":
        q = q.filter(Document.status != Document.DRAFT,
                     Document.id.in_(_my_line_doc_ids(emp_id, [ApprovalLine.REFERENCE])))
    elif box == "temp":
        q = q.filter(Document.drafter_id == emp_id, Document.status == Document.DRAFT)
    elif box == "all":
        pass
    else:
        return None
    return q


def apply_filters(q, args):
    if args.get("date_from"):
        try:
            q = q.filter(Document.created_at >= datetime.strptime(args["date_from"], "%Y-%m-%d"))
        except ValueError:
            pass
    if args.get("date_to"):
        try:
            q = q.filter(Document.created_at < datetime.strptime(args["date_to"], "%Y-%m-%d") + timedelta(days=1))
        except ValueError:
            pass
    if args.get("form"):
        q = q.join(FormTemplate, Document.form_template_id == FormTemplate.id).filter(FormTemplate.code == args["form"])
    if args.get("status"):
        q = q.filter(Document.status == args["status"])
    if args.get("title"):
        q = q.filter(Document.title.contains(args["title"]))
    if args.get("doc_no"):
        q = q.filter(Document.doc_no.contains(args["doc_no"]))
    if args.get("drafter"):
        q = q.join(Employee, Document.drafter_id == Employee.id).filter(Employee.name.contains(args["drafter"]))
    return q


def unread_doc_ids(employee, doc_ids):
    """내 결재선(대기/참조) 중 아직 열람하지 않은 문서 id."""
    if not doc_ids:
        return set()
    rows = (db.session.query(ApprovalLine.document_id)
            .filter(ApprovalLine.approver_id == employee.id, ApprovalLine.read_at.is_(None),
                    ApprovalLine.document_id.in_(doc_ids),
                    ApprovalLine.status.in_([ApprovalLine.PENDING, ApprovalLine.REF])).all())
    return {r[0] for r in rows}


def sidebar_counts(user):
    counts = {"notifications": Notification.query.filter_by(user_id=user.id, is_read=False).count()}
    if user.is_admin:
        counts["admin_review"] = Document.query.filter_by(status=Document.ADMIN_REVIEW).count()
    emp = user.employee
    if emp:
        counts["pending"] = box_query("pending", emp).count()
        ref_ids = [d.id for d in box_query("reference", emp).with_entities(Document.id)]
        counts["reference"] = len(unread_doc_ids(emp, ref_ids))
        counts["temp"] = box_query("temp", emp).count()
        counts["rejected"] = (Document.query.filter_by(drafter_id=emp.id, status=Document.REJECTED)
                              .filter(~Document.id.in_(
                                  db.session.query(Document.parent_document_id)
                                  .filter(Document.parent_document_id.isnot(None)))).count())
        # RPT-01: 오류가 남은 임시저장 건수
        error_doc_ids = (db.session.query(ValidationLog.document_id)
                         .filter(ValidationLog.user_id == user.id, ValidationLog.level == "ERROR",
                                 ValidationLog.document_id.isnot(None)))
        counts["error_drafts"] = (Document.query.filter(
            Document.drafter_id == emp.id, Document.status == Document.DRAFT,
            Document.id.in_(error_doc_ids)).count())
    return counts
