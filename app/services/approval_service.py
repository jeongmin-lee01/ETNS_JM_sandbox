"""전자결재 상태 전이. 문서 status 변경은 반드시 이 모듈을 통해서만 수행한다.

DRAFT --상신--> IN_PROGRESS --최종승인--> APPROVED
                   |   ^
                 반려  재상신(새 버전 DRAFT 생성 후 상신)
                   v   |
                REJECTED / WITHDRAWN(회수)
"""
import json
from datetime import datetime

from ..extensions import db
from ..models import (
    ApprovalHistory, ApprovalLine, Attachment, Document, ScenarioAttempt,
)
from . import notification_service as noti
from .approval_line_service import find_authority
from .doc_service import assign_doc_no
from .scoring_service import score_attempt
from .validation_service import errors_of, log_issues, validate_document, warnings_of

BOT_MAX_STEPS = 20


class ApprovalError(Exception):
    pass


def _history(doc, actor, action, comment=None, is_bot=False):
    doc.histories.append(ApprovalHistory(actor_id=actor.id, action=action, comment=comment, is_bot=is_bot))


def _activate(line):
    line.status = ApprovalLine.PENDING
    line.pending_since = datetime.now()
    doc = line.document
    doc.current_step = line.step
    noti.notify_employee(line.approver, "APPROVAL_REQUEST",
                         f"[결재 요청] {doc.drafter.label}: {doc.title}", noti.doc_link(doc))


# ------------------------------------------------------------------ 상신
def submit(doc, user, acknowledge_warnings=False):
    """상신. 반환: (성공여부, 이슈목록)"""
    if doc.status != Document.DRAFT:
        raise ApprovalError("임시저장 상태의 문서만 상신할 수 있습니다.")
    if doc.drafter_id != user.employee_id:
        raise ApprovalError("기안자만 상신할 수 있습니다.")

    issues = validate_document(doc)
    errors, warnings = errors_of(issues), warnings_of(issues)
    if errors or (warnings and not acknowledge_warnings):
        if errors:
            log_issues(user, doc, issues)
            noti.check_repeated_errors(user)
            db.session.commit()
        return False, issues

    log_issues(user, doc, warnings)
    assign_doc_no(doc)
    doc.status = Document.IN_PROGRESS
    doc.submitted_at = datetime.now()
    doc.completed_at = None
    for l in doc.lines:
        l.status = ApprovalLine.REF if l.line_type == ApprovalLine.REFERENCE else ApprovalLine.WAITING
        l.acted_at = l.read_at = l.comment = None
    _history(doc, doc.drafter, "RESUBMIT" if doc.parent_document_id else "SUBMIT")

    for l in doc.reference_lines:
        noti.notify_employee(l.approver, "REFERENCE",
                             f"[참조] {doc.drafter.label}: {doc.title}", noti.doc_link(doc))
    seq = doc.sequential_lines
    _activate(seq[0])

    attempt = doc.scenario_attempt
    if attempt:
        score_attempt(attempt, doc)
        noti.notify_admins("SCENARIO_SUBMIT",
                           f"[시나리오 제출] {user.display_name}: '{attempt.scenario.title}' {attempt.score}점",
                           noti.doc_link(doc))
    db.session.flush()
    run_bots(doc)
    db.session.commit()
    return True, issues


# ------------------------------------------------------------------ 승인 / 반려
def _lock_line(doc, employee):
    line = doc.current_line
    if doc.status != Document.IN_PROGRESS or line is None:
        raise ApprovalError("결재 진행중인 문서가 아닙니다.")
    if line.approver_id != employee.id:
        raise ApprovalError("현재 결재 차례가 아닙니다.")
    # 동시성 제어: PENDING 상태일 때만 갱신
    updated = (ApprovalLine.query.filter_by(id=line.id, status=ApprovalLine.PENDING)
               .update({"status": "PROCESSING"}, synchronize_session=False))
    if updated == 0:
        raise ApprovalError("이미 처리된 문서입니다.")
    db.session.refresh(line)
    return line


def approve(doc, employee, comment=None, is_bot=False):
    line = _lock_line(doc, employee)
    now = datetime.now()
    line.status = ApprovalLine.APPROVED
    line.comment = comment
    line.acted_at = now
    line.read_at = line.read_at or now

    remaining = [l for l in doc.sequential_lines if l.step > line.step]
    action = "AGREE" if line.line_type == ApprovalLine.AGREEMENT else "APPROVE"

    # 전결: 최종 결재권자가 승인하면 이후 '결재' 단계는 생략 (합의는 유지)
    authority = find_authority(doc.form_template_id, doc.total_amount)
    if (line.line_type == ApprovalLine.APPROVAL and authority
            and employee.duty.level >= authority.final_duty.level):
        skipped = [l for l in remaining if l.line_type == ApprovalLine.APPROVAL]
        if skipped:
            for l in skipped:
                l.status = ApprovalLine.SKIPPED
            action = "FINAL_DELEGATE"
        remaining = [l for l in remaining if l.status != ApprovalLine.SKIPPED]

    _history(doc, employee, action, comment, is_bot)
    db.session.flush()

    if remaining:
        _activate(remaining[0])
        noti.notify_employee(doc.drafter, "APPROVED_STEP",
                             f"[승인] {employee.label}님이 '{doc.title}'을(를) 승인했습니다.", noti.doc_link(doc))
    else:
        attempt = doc.scenario_attempt
        if attempt:
            # 시나리오 연결 문서는 봇/결재선을 통과한 뒤 관리자 수기 검토가 필요
            doc.status = Document.ADMIN_REVIEW
            doc.current_step = 0
            noti.notify_employee(doc.drafter, "ADMIN_REVIEW_WAIT",
                                 f"[검토 대기] '{doc.title}' 결재가 끝나 관리자 검토를 기다리고 있습니다.",
                                 noti.doc_link(doc))
            noti.notify_admins("ADMIN_REVIEW_REQUEST",
                               f"[관리자 검토 요청] {doc.drafter.label}: '{doc.title}'",
                               noti.doc_link(doc), dedupe_key=f"admrev-{doc.id}")
        else:
            doc.status = Document.APPROVED
            doc.completed_at = now
            doc.current_step = 0
            noti.notify_employee(doc.drafter, "COMPLETED",
                                 f"[결재완료] '{doc.title}' 최종 승인되었습니다.", noti.doc_link(doc))
    if not is_bot:
        run_bots(doc)
        db.session.commit()


def reject(doc, employee, comment, is_bot=False):
    if not comment or not comment.strip():
        raise ApprovalError("반려 사유를 입력하세요.")
    line = _lock_line(doc, employee)
    now = datetime.now()
    line.status = ApprovalLine.REJECTED
    line.comment = comment.strip()
    line.acted_at = now
    line.read_at = line.read_at or now
    doc.status = Document.REJECTED
    doc.current_step = 0
    action = "DISAGREE" if line.line_type == ApprovalLine.AGREEMENT else "REJECT"
    _history(doc, employee, action, comment.strip(), is_bot)
    noti.notify_employee(doc.drafter, "REJECTED",
                         f"[반려] {employee.label}: '{doc.title}' - {comment.strip()[:80]}", noti.doc_link(doc))
    if not is_bot:
        db.session.commit()


# ------------------------------------------------------------------ 관리자 수기 검토 (시나리오 문서)
def admin_approve(doc, actor_employee, comment=None):
    if doc.status != Document.ADMIN_REVIEW:
        raise ApprovalError("관리자 검토 대기 상태의 문서만 처리할 수 있습니다.")
    now = datetime.now()
    doc.status = Document.APPROVED
    doc.completed_at = now
    _history(doc, actor_employee, "ADMIN_APPROVE", (comment or "").strip() or None)
    attempt = doc.scenario_attempt
    if attempt:
        attempt.status = ScenarioAttempt.COMPLETED
        attempt.completed_at = now
    noti.notify_employee(doc.drafter, "COMPLETED",
                         f"[결재완료] 관리자 검토 통과: '{doc.title}'", noti.doc_link(doc))
    db.session.commit()


def admin_reject(doc, actor_employee, comment):
    if doc.status != Document.ADMIN_REVIEW:
        raise ApprovalError("관리자 검토 대기 상태의 문서만 처리할 수 있습니다.")
    if not comment or not comment.strip():
        raise ApprovalError("반려 사유를 입력하세요.")
    doc.status = Document.REJECTED
    _history(doc, actor_employee, "ADMIN_REJECT", comment.strip())
    noti.notify_employee(doc.drafter, "REJECTED",
                         f"[관리자 반려] '{doc.title}' - {comment.strip()[:80]}", noti.doc_link(doc))
    db.session.commit()


# ------------------------------------------------------------------ 회수 / 재상신
def can_withdraw(doc, employee):
    if doc.status != Document.IN_PROGRESS or doc.drafter_id != employee.id:
        return False
    seq = doc.sequential_lines
    return bool(seq) and seq[0].status == ApprovalLine.PENDING and seq[0].read_at is None


def withdraw(doc, employee):
    if not can_withdraw(doc, employee):
        raise ApprovalError("첫 결재자가 문서를 확인하기 전에만 회수할 수 있습니다.")
    doc.status = Document.WITHDRAWN
    doc.current_step = 0
    for l in doc.sequential_lines:
        l.status = ApprovalLine.WAITING
        l.pending_since = None
    _history(doc, employee, "WITHDRAW")
    db.session.commit()


def resubmit_copy(doc, employee):
    """반려/회수 문서를 복사하여 새 버전 DRAFT 생성 (원문서는 보존)."""
    if doc.status not in (Document.REJECTED, Document.WITHDRAWN) or doc.drafter_id != employee.id:
        raise ApprovalError("반려 또는 회수된 본인 문서만 재상신할 수 있습니다.")
    existing = Document.query.filter_by(parent_document_id=doc.id).first()
    if existing:
        return existing
    new = Document(
        form_template_id=doc.form_template_id, drafter_id=doc.drafter_id, title=doc.title,
        content=doc.content, total_amount=doc.total_amount, ref_document_id=doc.ref_document_id,
        parent_document_id=doc.id, version=(doc.version or 1) + 1,
        scenario_attempt_id=doc.scenario_attempt_id,
    )
    db.session.add(new)
    for l in doc.lines:
        new.lines.append(ApprovalLine(
            approver_id=l.approver_id, line_type=l.line_type, step=l.step,
            status=ApprovalLine.REF if l.line_type == ApprovalLine.REFERENCE else ApprovalLine.WAITING))
    for a in doc.attachments:
        new.attachments.append(Attachment(original_name=a.original_name, stored_path=a.stored_path,
                                          size=a.size, mime=a.mime))
    if doc.scenario_attempt:
        doc.scenario_attempt.status = ScenarioAttempt.IN_PROGRESS
    db.session.flush()
    if doc.scenario_attempt:
        doc.scenario_attempt.document_id = new.id
    db.session.commit()
    return new


# ------------------------------------------------------------------ 자동 결재 봇
def run_bots(doc):
    """현재 결재자가 가상 사원이면 규칙에 따라 자동 처리한다.

    - strict  : 경고(WARNING)가 하나라도 있으면 사유를 적어 반려
    - lenient : 승인
    """
    for _ in range(BOT_MAX_STEPS):
        if doc.status != Document.IN_PROGRESS:
            return
        line = doc.current_line
        if line is None or not line.approver.is_virtual:
            return
        bot = line.approver
        line.read_at = datetime.now()
        warnings = warnings_of(validate_document(doc))
        if bot.bot_mode == "strict" and warnings:
            reasons = "\n".join(f"- {w['message']}" for w in warnings)
            reject(doc, bot, f"[자동결재] 아래 사항을 수정하여 재상신 바랍니다.\n{reasons}", is_bot=True)
        else:
            approve(doc, bot, "[자동결재] 내용 확인했습니다.", is_bot=True)
        db.session.flush()


def mark_read(doc, employee):
    changed = False
    for l in doc.lines:
        if l.approver_id == employee.id and l.read_at is None and (
                l.status == ApprovalLine.PENDING or l.line_type == ApprovalLine.REFERENCE) \
                and doc.status != Document.DRAFT:
            l.read_at = datetime.now()
            changed = True
    if changed:
        db.session.commit()


def version_diff(doc):
    """재상신 문서와 이전 버전의 변경 필드 목록."""
    parent = doc.parent_document
    if not parent:
        return []
    changes = []
    if parent.title != doc.title:
        changes.append(("제목", parent.title, doc.title))
    old, new = parent.data, doc.data
    for f in doc.form_template.schema.get("fields", []):
        name = f["name"]
        if old.get(name) != new.get(name):
            if f["type"] == "table":
                changes.append((f["label"], f"{len(old.get(name) or [])}행", f"{len(new.get(name) or [])}행 (내용 변경)"))
            else:
                changes.append((f["label"], old.get(name), new.get(name)))
    old_line = [(l.approver_id, l.line_type) for l in parent.lines]
    new_line = [(l.approver_id, l.line_type) for l in doc.lines]
    if old_line != new_line:
        changes.append(("결재선", " → ".join(l.approver.name for l in parent.lines),
                        " → ".join(l.approver.name for l in doc.lines)))
    if len(parent.attachments) != len(doc.attachments):
        changes.append(("첨부파일", f"{len(parent.attachments)}개", f"{len(doc.attachments)}개"))
    return changes


def dumps(issues):
    return json.dumps(issues, ensure_ascii=False)
