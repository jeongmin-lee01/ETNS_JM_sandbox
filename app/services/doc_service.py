"""문서 입력 파싱, 금액 계산, 임시저장, 채번, 첨부파일."""
import json
import os
import uuid
from datetime import datetime

from flask import current_app

from ..extensions import db
from ..models import AccountCode, ApprovalLine, Attachment, Document, Employee


def parse_int(value):
    if value is None:
        return None
    if isinstance(value, int):
        return value
    s = str(value).replace(",", "").strip()
    if not s:
        return None
    try:
        return int(float(s))
    except ValueError:
        return None


def parse_form_data(form_template, form):
    """request.form -> 문서 content dict."""
    data = {}
    for field in form_template.schema.get("fields", []):
        name, ftype = field["name"], field["type"]
        if ftype == "table":
            columns = field.get("columns", [])
            col_values = {c["name"]: form.getlist(f"{name}__{c['name']}") for c in columns}
            row_count = max((len(v) for v in col_values.values()), default=0)
            rows = []
            for i in range(row_count):
                row = {}
                for c in columns:
                    vals = col_values[c["name"]]
                    raw = vals[i] if i < len(vals) else ""
                    row[c["name"]] = parse_int(raw) if c["type"] == "number" else (raw or "").strip()
                if any(v not in (None, "") for v in row.values()):
                    rows.append(row)
            data[name] = rows
        elif ftype in ("number", "ref_document"):
            data[name] = parse_int(form.get(name))
        elif ftype == "clauses":
            # 체크박스 다중 선택 → 선택된 조항 코드 리스트
            allowed = {opt["code"] for opt in field.get("options", [])}
            data[name] = [v for v in form.getlist(name) if v in allowed]
        else:
            data[name] = (form.get(name) or "").strip()
    return data


def parse_line_specs(form):
    """결재선 입력 -> [(Employee, line_type)]"""
    emp_ids = form.getlist("line_emp")
    types = form.getlist("line_type")
    specs = []
    for emp_id, ltype in zip(emp_ids, types):
        emp = db.session.get(Employee, parse_int(emp_id) or 0)
        if emp and ltype in ApprovalLine.TYPE_LABELS:
            specs.append((emp, ltype))
    return specs


def compute_total(form_template, data):
    spec = form_template.schema.get("amount", {})
    if "field" in spec:
        return parse_int(data.get(spec["field"])) or 0
    if "table" in spec:
        total = 0
        where = spec.get("where", {})
        for row in data.get(spec["table"], []) or []:
            if all(row.get(k) == v for k, v in where.items()):
                total += parse_int(row.get(spec["column"])) or 0
        return total
    return 0


def account_map():
    return {a.code: a for a in AccountCode.query.all()}


def save_draft(doc, form_template, drafter, title, data, line_specs, scenario_attempt_id=None):
    if doc is None:
        doc = Document(form_template_id=form_template.id, drafter_id=drafter.id,
                       scenario_attempt_id=scenario_attempt_id)
        db.session.add(doc)
    doc.title = (title or "")[:200]
    doc.content = json.dumps(data, ensure_ascii=False)
    doc.total_amount = compute_total(form_template, data)
    doc.ref_document_id = data.get("ref_document") or None
    set_lines(doc, line_specs)
    return doc


def set_lines(doc, line_specs):
    doc.lines.clear()
    db.session.flush()
    step = 0
    for emp, ltype in line_specs:
        if ltype == ApprovalLine.REFERENCE:
            doc.lines.append(ApprovalLine(approver_id=emp.id, line_type=ltype, step=0,
                                          status=ApprovalLine.REF))
        else:
            step += 1
            doc.lines.append(ApprovalLine(approver_id=emp.id, line_type=ltype, step=step,
                                          status=ApprovalLine.WAITING))


def assign_doc_no(doc):
    if doc.doc_no:
        return
    year = datetime.now().year
    prefix = f"{doc.drafter.department.code}-{doc.form_template.type_code}-{year}-"
    last = (Document.query.filter(Document.doc_no.like(f"{prefix}%"))
            .order_by(Document.doc_no.desc()).first())
    seq = int(last.doc_no.rsplit("-", 1)[1]) + 1 if last else 1
    doc.doc_no = f"{prefix}{seq:04d}"


def allowed_file(filename):
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    return ext in current_app.config["ALLOWED_EXTENSIONS"]


def save_attachments(doc, files):
    """업로드 파일 저장. 허용되지 않은 파일명 목록 반환."""
    rejected = []
    for f in files:
        if not f or not f.filename:
            continue
        if not allowed_file(f.filename):
            rejected.append(f.filename)
            continue
        ext = f.filename.rsplit(".", 1)[-1].lower()
        stored = f"{uuid.uuid4().hex}.{ext}"
        folder = current_app.config["UPLOAD_FOLDER"]
        path = os.path.join(folder, stored)
        f.save(path)
        doc.attachments.append(Attachment(
            original_name=os.path.basename(f.filename.replace("\\", "/"))[:200],
            stored_path=stored, size=os.path.getsize(path), mime=f.mimetype,
        ))
    return rejected
