import os

from flask import (
    Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request,
    send_from_directory, url_for,
)
from flask_login import current_user, login_required
from sqlalchemy import or_

from ..extensions import db
from ..models import (
    AccountCode, ApprovalLine, Attachment, Department, Document, Employee, FormTemplate,
    ScenarioAttempt,
)
from ..services import approval_service as svc
from ..services.approval_line_service import find_authority, recommend_line, serialize_specs
from ..services.doc_service import (
    compute_total, parse_form_data, parse_int, parse_line_specs, save_attachments, save_draft,
)
from ..services.validation_service import validate
from . import employee_required

bp = Blueprint("documents", __name__)


# ---------------------------------------------------------------- 권한
def can_view(doc, user):
    if user.is_admin:
        return True
    emp = user.employee
    if emp is None:
        return False
    if doc.drafter_id == emp.id:
        return True
    if doc.status == Document.DRAFT:
        return False
    return any(l.approver_id == emp.id for l in doc.lines)


def get_doc_or_404(doc_id):
    doc = db.session.get(Document, doc_id)
    if doc is None:
        abort(404)
    if not can_view(doc, current_user):
        abort(403)
    return doc


def editor_context(form_template, doc=None, attempt=None, issues=None, form_values=None):
    emp = current_user.employee
    schema = form_template.schema
    ref_options = {}
    for f in schema.get("fields", []):
        if f["type"] == "ref_document":
            ref_options[f["name"]] = (
                Document.query.join(FormTemplate, Document.form_template_id == FormTemplate.id)
                .join(Employee, Document.drafter_id == Employee.id)
                .filter(FormTemplate.code == f["ref_form"], Document.status == Document.APPROVED,
                        or_(Document.drafter_id == emp.id, Employee.department_id == emp.department_id))
                .order_by(Document.completed_at.desc()).all())
    if form_values is not None:
        data, title, lines = form_values["data"], form_values["title"], form_values["lines"]
    elif doc is not None:
        data, title = doc.data, doc.title
        lines = [(l.approver, l.line_type) for l in doc.lines]
    else:
        data, title, lines = {}, "", []
    departments = Department.query.order_by(Department.id).all()
    return dict(
        form_template=form_template, schema=schema, doc=doc, attempt=attempt, data=data, title=title,
        lines=serialize_specs(lines), issues=issues or [],
        accounts=AccountCode.query.order_by(AccountCode.code).all(),
        departments=departments, ref_options=ref_options,
        employees=Employee.query.order_by(Employee.department_id).all(),
    )


# ---------------------------------------------------------------- 작성/수정
@bp.route("/documents/new")
@employee_required
def new():
    code = request.args.get("form")
    if not code:
        forms = FormTemplate.query.filter_by(is_active=True).order_by(FormTemplate.id).all()
        return render_template("documents/choose.html", forms=forms)
    form_template = FormTemplate.query.filter_by(code=code, is_active=True).first_or_404()
    attempt = None
    if request.args.get("attempt"):
        attempt = ScenarioAttempt.query.filter_by(id=parse_int(request.args["attempt"]),
                                                  user_id=current_user.id).first_or_404()
    return render_template("documents/editor.html", **editor_context(form_template, attempt=attempt))


@bp.route("/documents/<int:doc_id>/edit")
@employee_required
def edit(doc_id):
    doc = get_doc_or_404(doc_id)
    if doc.status != Document.DRAFT or doc.drafter_id != current_user.employee_id:
        flash("임시저장 상태의 본인 문서만 수정할 수 있습니다.", "warning")
        return redirect(url_for("documents.detail", doc_id=doc.id))
    return render_template("documents/editor.html",
                           **editor_context(doc.form_template, doc=doc, attempt=doc.scenario_attempt))


@bp.route("/documents/save", methods=["POST"])
@employee_required
def save():
    emp = current_user.employee
    form_template = FormTemplate.query.filter_by(code=request.form.get("form_code")).first_or_404()
    doc = None
    if request.form.get("doc_id"):
        doc = db.session.get(Document, parse_int(request.form["doc_id"]))
        if doc is None or doc.drafter_id != emp.id or doc.status != Document.DRAFT:
            abort(403)
    attempt = None
    if request.form.get("attempt_id"):
        attempt = ScenarioAttempt.query.filter_by(id=parse_int(request.form["attempt_id"]),
                                                  user_id=current_user.id).first()

    data = parse_form_data(form_template, request.form)
    title = (request.form.get("title") or "").strip()
    specs = parse_line_specs(request.form)
    doc = save_draft(doc, form_template, emp, title, data, specs,
                     scenario_attempt_id=attempt.id if attempt else None)
    db.session.flush()
    if attempt and attempt.document_id is None:
        attempt.document_id = doc.id

    # 첨부 삭제/추가
    remove_ids = {parse_int(x) for x in request.form.getlist("remove_attachment")}
    for a in list(doc.attachments):
        if a.id in remove_ids:
            doc.attachments.remove(a)
    rejected = save_attachments(doc, request.files.getlist("attachments"))
    db.session.commit()
    if rejected:
        flash(f"허용되지 않은 파일 형식이라 제외했습니다: {', '.join(rejected)} (pdf/jpg/png/xlsx만 가능)", "warning")

    if request.form.get("action") == "submit":
        try:
            ok, issues = svc.submit(doc, current_user, acknowledge_warnings=bool(request.form.get("acknowledge")))
        except svc.ApprovalError as e:
            flash(str(e), "danger")
            return redirect(url_for("documents.edit", doc_id=doc.id))
        if not ok:
            has_error = any(i["level"] == "ERROR" for i in issues)
            flash("오류를 수정한 후 다시 상신하세요." if has_error
                  else "경고 사항을 확인하세요. 그대로 상신하려면 '경고 확인 후 상신'을 누르세요.",
                  "danger" if has_error else "warning")
            return render_template("documents/editor.html",
                                   **editor_context(form_template, doc=doc, attempt=doc.scenario_attempt,
                                                    issues=issues))
        flash(f"상신되었습니다. (문서번호 {doc.doc_no})", "success")
        return redirect(url_for("documents.detail", doc_id=doc.id))

    flash("임시저장되었습니다.", "success")
    return redirect(url_for("documents.edit", doc_id=doc.id))


@bp.route("/documents/<int:doc_id>/delete", methods=["POST"])
@employee_required
def delete(doc_id):
    doc = get_doc_or_404(doc_id)
    if doc.status != Document.DRAFT or doc.drafter_id != current_user.employee_id:
        abort(403)
    attempt = ScenarioAttempt.query.filter_by(document_id=doc.id).first()
    if attempt:
        attempt.document_id = doc.parent_document_id
    db.session.delete(doc)
    db.session.commit()
    flash("임시저장 문서를 삭제했습니다.", "info")
    return redirect(url_for("boxes.box", box="temp"))


# ---------------------------------------------------------------- 상세 / 결재 처리
@bp.route("/documents/<int:doc_id>")
@login_required
def detail(doc_id):
    doc = get_doc_or_404(doc_id)
    emp = current_user.employee
    if emp:
        svc.mark_read(doc, emp)
    current = doc.current_line
    is_my_turn = bool(emp and current and current.approver_id == emp.id and doc.status == Document.IN_PROGRESS)
    children = Document.query.filter_by(parent_document_id=doc.id).all()
    authority = find_authority(doc.form_template_id, doc.total_amount)
    accounts = {a.code: a.name for a in AccountCode.query.all()}
    return render_template(
        "documents/detail.html", doc=doc, is_my_turn=is_my_turn, current=current,
        can_withdraw=bool(emp and svc.can_withdraw(doc, emp)),
        can_resubmit=bool(emp and doc.drafter_id == emp.id
                          and doc.status in (Document.REJECTED, Document.WITHDRAWN)),
        children=children, diff=svc.version_diff(doc), authority=authority, accounts=accounts,
        attempt=doc.scenario_attempt if doc.scenario_attempt and doc.scenario_attempt.user_id == current_user.id else None,
    )


def _action(doc_id, fn, success_msg, *args):
    doc = get_doc_or_404(doc_id)
    try:
        result = fn(doc, current_user.employee, *args)
    except svc.ApprovalError as e:
        db.session.rollback()
        flash(str(e), "danger")
        return redirect(url_for("documents.detail", doc_id=doc_id))
    flash(success_msg, "success")
    if isinstance(result, Document):
        return redirect(url_for("documents.edit", doc_id=result.id))
    return redirect(url_for("documents.detail", doc_id=doc_id))


@bp.route("/documents/<int:doc_id>/approve", methods=["POST"])
@employee_required
def approve(doc_id):
    return _action(doc_id, svc.approve, "승인 처리되었습니다.", request.form.get("comment") or None)


@bp.route("/documents/<int:doc_id>/reject", methods=["POST"])
@employee_required
def reject(doc_id):
    return _action(doc_id, svc.reject, "반려 처리되었습니다.", request.form.get("comment") or "")


@bp.route("/documents/<int:doc_id>/withdraw", methods=["POST"])
@employee_required
def withdraw(doc_id):
    return _action(doc_id, svc.withdraw, "문서를 회수했습니다.")


@bp.route("/documents/<int:doc_id>/resubmit", methods=["POST"])
@employee_required
def resubmit(doc_id):
    return _action(doc_id, svc.resubmit_copy, "재상신용 문서가 생성되었습니다. 내용을 수정한 후 상신하세요.")


@bp.route("/documents/<int:doc_id>/print")
@login_required
def print_view(doc_id):
    doc = get_doc_or_404(doc_id)
    accounts = {a.code: a.name for a in AccountCode.query.all()}
    return render_template("documents/print.html", doc=doc, accounts=accounts)


@bp.route("/attachments/<int:att_id>")
@login_required
def download(att_id):
    att = db.session.get(Attachment, att_id)
    if att is None:
        abort(404)
    if not can_view(att.document, current_user):
        abort(403)
    folder = current_app.config["UPLOAD_FOLDER"]
    if not os.path.exists(os.path.join(folder, att.stored_path)):
        abort(404)
    return send_from_directory(folder, att.stored_path, as_attachment=True, download_name=att.original_name)


# ---------------------------------------------------------------- API
@bp.route("/api/documents/validate", methods=["POST"])
@employee_required
def api_validate():
    form_template = FormTemplate.query.filter_by(code=request.form.get("form_code")).first_or_404()
    data = parse_form_data(form_template, request.form)
    specs = parse_line_specs(request.form)
    total = compute_total(form_template, data)
    attachment_count = parse_int(request.form.get("attachment_count")) or 0
    issues = validate(form_template, request.form.get("title"), data, specs,
                      current_user.employee, attachment_count, total)
    return jsonify({"total": total, "issues": issues})


@bp.route("/api/approval-line/recommend")
@employee_required
def api_recommend():
    form_template = FormTemplate.query.filter_by(code=request.args.get("form")).first_or_404()
    amount = parse_int(request.args.get("amount")) or 0
    specs, authority = recommend_line(current_user.employee, form_template.id, amount)
    return jsonify({
        "lines": serialize_specs(specs),
        "authority": {
            "final_duty": authority.final_duty.name,
            "agreement": authority.agreement_department.name if authority.agreement_department else None,
        } if authority else None,
    })


@bp.route("/api/employees")
@employee_required
def api_employees():
    q = (request.args.get("q") or "").strip()
    query = Employee.query
    if q:
        query = query.filter(Employee.name.contains(q))
    return jsonify([{
        "id": e.id, "name": e.name, "position": e.position.name, "duty": e.duty.name,
        "department": e.department.name, "is_virtual": e.is_virtual,
    } for e in query.limit(50)])
