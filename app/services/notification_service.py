"""업무 알림 (교육자·관리자 공통 + 관리자 전용 업무 알림)."""
from datetime import datetime, timedelta

from flask import url_for

from ..extensions import db
from ..models import ApprovalLine, Document, Notification, User, ValidationLog

REPEATED_ERROR_THRESHOLD = 3
DELAY_HOURS = 24


def notify_user(user, ntype, message, link=None, dedupe_key=None):
    if user is None or not user.is_active:
        return None
    if dedupe_key and Notification.query.filter_by(user_id=user.id, dedupe_key=dedupe_key).first():
        return None
    n = Notification(user_id=user.id, type=ntype, message=message[:250], link_url=link, dedupe_key=dedupe_key)
    db.session.add(n)
    return n


def notify_employee(employee, ntype, message, link=None, dedupe_key=None):
    if employee is None:
        return None
    return notify_user(employee.user, ntype, message, link, dedupe_key)


def notify_admins(ntype, message, link=None, dedupe_key=None):
    for admin in User.query.filter_by(role=User.ROLE_ADMIN).all():
        notify_user(admin, ntype, message, link, dedupe_key)


def doc_link(doc):
    return url_for("documents.detail", doc_id=doc.id)


def check_repeated_errors(user):
    """같은 오류를 3회 이상 반복한 교육자를 관리자에게 알림."""
    if user is None or user.is_admin:
        return
    rows = (db.session.query(ValidationLog.rule_code, db.func.count(ValidationLog.id))
            .filter(ValidationLog.user_id == user.id, ValidationLog.level == "ERROR")
            .group_by(ValidationLog.rule_code).all())
    for code, cnt in rows:
        if cnt >= REPEATED_ERROR_THRESHOLD:
            notify_admins("ERROR_REPEAT",
                          f"[오류 다발] {user.display_name}({user.username}) 님이 {code} 오류를 {cnt}회 반복했습니다.",
                          url_for("admin.histories", user_id=user.id),
                          dedupe_key=f"err-{user.id}-{code}")


def check_delays():
    """24시간 이상 미처리된 결재를 관리자에게 알림."""
    limit = datetime.now() - timedelta(hours=DELAY_HOURS)
    lines = (ApprovalLine.query.join(Document)
             .filter(ApprovalLine.status == ApprovalLine.PENDING,
                     Document.status == Document.IN_PROGRESS,
                     ApprovalLine.pending_since < limit).all())
    for l in lines:
        notify_admins("DELAY",
                      f"[결재 지연] {l.document.title} - {l.approver.label} 결재가 {DELAY_HOURS}시간 이상 지연 중입니다.",
                      doc_link(l.document), dedupe_key=f"delay-{l.id}")
    if lines:
        db.session.commit()
