"""문서 작성 오류 검증 엔진 (VAL-01 ~ VAL-13).

반환되는 이슈: {"code", "level", "field", "message"}
 - level ERROR   : 상신 차단
 - level WARNING : 확인 후 상신 가능 (자동결재 봇 strict 모드는 반려)
"""
from datetime import date, datetime, timedelta

from ..extensions import db
from ..models import ApprovalLine, Document, ValidationLog, ValidationRule
from .approval_line_service import find_authority
from .doc_service import account_map, parse_int

QUALIFIED_EVIDENCE = {"세금계산서", "카드영수증", "현금영수증"}
SMALL_EXPENSE_LIMIT = 30_000
# 2026년 최저임금 기준 연봉 하한 (월 2,096,270원 × 12)
MIN_ANNUAL_SALARY = 25_155_240
# NDA 유효기간 권장 상한 (개월)
NDA_MAX_TERM_MONTHS = 60
# 수습기간 권장 상한 (개월)
PROBATION_MAX_MONTHS = 3
CONTRACT_FORMS = {"EMPLOYMENT", "NDA", "SERVICE"}


def _rules():
    return {r.code: r for r in ValidationRule.query.all()}


def _empty(v):
    return v is None or (isinstance(v, str) and not v.strip()) or v == []


def _parse_date(value):
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def validate(form_template, title, data, line_specs, drafter, attachment_count, total_amount):
    rules = _rules()
    issues = []

    def add(code, field=None, message=None):
        rule = rules.get(code)
        if rule is None or not rule.is_active:
            return
        issues.append({
            "code": code, "level": rule.level, "field": field,
            "message": message or rule.message, "rule_name": rule.name,
        })

    schema = form_template.schema
    accounts = account_map()

    # VAL-01 필수 항목
    if _empty(title):
        add("VAL-01", "title", "제목을 입력하세요.")
    for field in schema.get("fields", []):
        name, label = field["name"], field["label"]
        value = data.get(name)
        if field["type"] == "table":
            rows = value or []
            if field.get("required") and not rows:
                add("VAL-01", name, f"{label}을(를) 1건 이상 입력하세요.")
            for i, row in enumerate(rows, start=1):
                for col in field.get("columns", []):
                    if col.get("required") and _empty(row.get(col["name"])):
                        add("VAL-01", f"{name}__{col['name']}__{i - 1}",
                            f"{label} {i}행의 '{col['label']}'을(를) 입력하세요.")
        elif field.get("required") and _empty(value):
            add("VAL-01", name, f"'{label}'을(를) 입력하세요.")

    items = data.get("items") or []
    lines = data.get("lines") or []

    # VAL-02 지출 합계
    if "items" in data and "total" in data and items:
        item_sum = sum((parse_int(r.get("supply")) or 0) + (parse_int(r.get("vat")) or 0) for r in items)
        total = parse_int(data.get("total")) or 0
        if item_sum != total:
            add("VAL-02", "total",
                f"지출 내역 합계({item_sum:,}원)와 총 지출금액({total:,}원)이 일치하지 않습니다.")

    # VAL-03 차대 일치
    if lines:
        debit = sum(parse_int(r.get("amount")) or 0 for r in lines if r.get("side") == "차변")
        credit = sum(parse_int(r.get("amount")) or 0 for r in lines if r.get("side") == "대변")
        if debit != credit:
            add("VAL-03", "lines", f"차변 합계({debit:,}원)와 대변 합계({credit:,}원)가 일치하지 않습니다.")

    # VAL-11 부가세
    for i, r in enumerate(items):
        supply, vat = parse_int(r.get("supply")), parse_int(r.get("vat"))
        if supply and vat and abs(vat - round(supply * 0.1)) > 1:
            add("VAL-11", f"items__vat__{i}",
                f"지출 내역 {i + 1}행 부가세({vat:,}원)가 공급가액의 10%({round(supply * 0.1):,}원)와 다릅니다.")

    # VAL-07 증빙
    evidence = data.get("evidence_type")
    if evidence and evidence not in QUALIFIED_EVIDENCE and (total_amount or 0) > SMALL_EXPENSE_LIMIT:
        add("VAL-07", "evidence_type",
            f"3만원 초과 지출({total_amount:,}원)에 '{evidence}'은(는) 적격증빙이 아닙니다. "
            "세금계산서·카드영수증·현금영수증을 사용하세요.")

    # VAL-08 계정과목-적요
    for tname, rows in (("items", items), ("lines", lines)):
        for i, r in enumerate(rows):
            desc = (r.get("description") or r.get("memo") or "")
            acct = accounts.get(r.get("account"))
            if not desc or not acct:
                continue
            if any(k in desc for k in acct.keyword_list):
                continue
            suggested = [a.name for a in accounts.values()
                         if a.code != acct.code and any(k in desc for k in a.keyword_list)]
            if suggested:
                add("VAL-08", f"{tname}__account__{i}",
                    f"{i + 1}행 적요 '{desc}'에는 '{acct.name}'보다 '{suggested[0]}' 계정이 적합해 보입니다.")

    # VAL-09 날짜
    today = date.today()
    for field in schema.get("fields", []):
        if field["type"] != "date" or field.get("future_ok"):
            continue
        d = _parse_date(data.get(field["name"]))
        if d and (d > today or d < today - timedelta(days=90)):
            add("VAL-09", field["name"],
                f"'{field['label']}'({d})이(가) 미래이거나 90일 이상 지난 날짜입니다.")

    # VAL-10 연결 품의서
    ref_id = data.get("ref_document")
    if ref_id:
        ref = db.session.get(Document, ref_id)
        if ref is None or ref.status != Document.APPROVED:
            add("VAL-10", "ref_document", "연결한 문서가 결재완료 상태가 아닙니다.")
        elif (total_amount or 0) > (ref.total_amount or 0):
            add("VAL-10", "ref_document",
                f"품의 금액({ref.total_amount:,}원)을 초과한 지출({total_amount:,}원)입니다.")

    # VAL-12 첨부
    if form_template.requires_attachment and attachment_count == 0:
        add("VAL-12", "attachments", "증빙 첨부파일을 1개 이상 첨부하세요.")

    # ---- CONTRACT-01: 계약서 전용 검증 (VAL-20 ~ VAL-26) ------------------
    if form_template.code in CONTRACT_FORMS:
        _validate_contract(form_template, data, add)

    # 결재선 검증
    approvals = [(e, t) for e, t in line_specs if t == ApprovalLine.APPROVAL]
    agreements = [(e, t) for e, t in line_specs if t == ApprovalLine.AGREEMENT]
    authority = find_authority(form_template.id, total_amount)

    # VAL-06 본인 지정
    if any(e.id == drafter.id for e, _ in line_specs):
        add("VAL-06", "approval_line")

    # VAL-04 권한
    if not approvals:
        add("VAL-04", "approval_line", "결재선에 결재자를 1명 이상 지정하세요.")
    elif authority:
        top = max(e.duty.level for e, _ in approvals)
        if top < authority.final_duty.level:
            add("VAL-04", "approval_line",
                f"{total_amount:,}원 {form_template.name}은(는) '{authority.final_duty.name}' 이상의 "
                f"결재가 필요합니다. (현재 최고 결재자 직책: "
                f"{max(approvals, key=lambda x: x[0].duty.level)[0].duty.name})")

    # VAL-13 합의 부서
    if authority and authority.agreement_department_id:
        # 합의 부서 소속 기안자라면 해당 부서장이 결재선에 있으면 충족
        if not any(e.department_id == authority.agreement_department_id for e, _ in agreements + approvals):
            add("VAL-13", "approval_line",
                f"이 문서는 '{authority.agreement_department.name}' 합의가 필요합니다. "
                "결재선에 해당 부서 담당자를 '합의'로 추가하세요.")

    # VAL-05 순서
    ranks = [e.position.rank for e, _ in approvals]
    if any(a > b for a, b in zip(ranks, ranks[1:])):
        add("VAL-05", "approval_line")

    return issues


def _validate_contract(form_template, data, add):
    """계약서(근로/NDA/용역) 전용 검증. add(code, field, message)."""
    schema = form_template.schema
    # 조항 필드 찾기
    clause_field = next((f for f in schema.get("fields", []) if f["type"] == "clauses"), None)
    if clause_field:
        selected = set(data.get(clause_field["name"]) or [])
        options = clause_field.get("options", [])
        # VAL-20: 필수 조항 누락
        missing = [o for o in options if o.get("kind") == "required" and o["code"] not in selected]
        if missing:
            add("VAL-20", clause_field["name"],
                "필수 조항 누락: " + ", ".join(o["label"] for o in missing))
        # VAL-21: 독소 조항 포함
        toxic_sel = [o for o in options if o.get("kind") == "toxic" and o["code"] in selected]
        for o in toxic_sel:
            add("VAL-21", clause_field["name"],
                f"독소 조항 포함: {o['label']} — {o.get('warn', '검토 필요')}")

    # 근로계약서 전용
    if form_template.code == "EMPLOYMENT":
        salary = parse_int(data.get("annual_salary")) or 0
        if 0 < salary < MIN_ANNUAL_SALARY:
            add("VAL-22", "annual_salary",
                f"연봉 {salary:,}원이 최저임금 기준 연봉({MIN_ANNUAL_SALARY:,}원) 미만입니다.")
        prob = parse_int(data.get("probation_months")) or 0
        if prob > PROBATION_MAX_MONTHS:
            add("VAL-23", "probation_months",
                f"수습기간 {prob}개월은 권장 상한({PROBATION_MAX_MONTHS}개월)을 초과합니다.")
        # 계약 기간 역전·종료일 누락
        ctype = data.get("contract_type") or ""
        start = _parse_date(data.get("start_date"))
        end = _parse_date(data.get("end_date"))
        if "정함 있음" in ctype and not end:
            add("VAL-26", "end_date", "계약직은 계약종료일을 반드시 입력하세요.")
        if start and end and end < start:
            add("VAL-25", "end_date", f"종료일({end})이 시작일({start})보다 앞섭니다.")

    # NDA 전용
    if form_template.code == "NDA":
        term = parse_int(data.get("term_months")) or 0
        if term > NDA_MAX_TERM_MONTHS:
            add("VAL-24", "term_months",
                f"비밀유지 유효기간 {term}개월은 권장 상한({NDA_MAX_TERM_MONTHS}개월)을 초과합니다.")

    # 용역계약 기간 역전
    if form_template.code == "SERVICE":
        start = _parse_date(data.get("period_start"))
        end = _parse_date(data.get("period_end"))
        if start and end and end < start:
            add("VAL-25", "period_end", f"용역 종료일({end})이 시작일({start})보다 앞섭니다.")


def validate_document(doc):
    specs = [(l.approver, l.line_type) for l in doc.lines]
    return validate(doc.form_template, doc.title, doc.data, specs, doc.drafter,
                    len(doc.attachments), doc.total_amount)


def errors_of(issues):
    return [i for i in issues if i["level"] == ValidationRule.ERROR]


def warnings_of(issues):
    return [i for i in issues if i["level"] == ValidationRule.WARNING]


def log_issues(user, doc, issues):
    for i in issues:
        db.session.add(ValidationLog(user_id=user.id if user else None, document_id=doc.id if doc else None,
                                     rule_code=i["code"], level=i["level"], field=i.get("field")))
