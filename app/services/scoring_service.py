"""시나리오 정답 조건 대비 자동 채점."""
import json
from datetime import datetime

from ..models import ApprovalLine, Document, Duty, ScenarioAttempt
from .doc_service import account_map, parse_int


def _rows(data):
    return (data.get("items") or []) + (data.get("lines") or [])


def evaluate(criteria, doc):
    data = doc.data
    accounts = account_map()
    results = []

    def check(label, passed, detail=""):
        results.append({"label": label, "passed": bool(passed), "detail": detail})

    if "title_keywords" in criteria:
        kws = criteria["title_keywords"]
        check(f"제목에 핵심어 포함 ({', '.join(kws)})", any(k in (doc.title or "") for k in kws),
              f"입력한 제목: {doc.title}")
    if "total_amount" in criteria:
        exp = criteria["total_amount"]
        check(f"금액 {exp:,}원", doc.total_amount == exp, f"입력 금액: {doc.total_amount or 0:,}원")
    if "account_names" in criteria:
        used = {accounts[r["account"]].name for r in _rows(data) if r.get("account") in accounts}
        for name in criteria["account_names"]:
            check(f"계정과목 '{name}' 사용", name in used, f"사용한 계정: {', '.join(sorted(used)) or '없음'}")
    for field, expected in (criteria.get("field_equals") or {}).items():
        actual = data.get(field)
        ok = actual in expected if isinstance(expected, list) else actual == expected
        exp_txt = " 또는 ".join(expected) if isinstance(expected, list) else expected
        check(f"{field_label(doc, field)} = {exp_txt}", ok, f"입력값: {actual or '없음'}")
    for field in criteria.get("fields_nonempty") or []:
        check(f"{field_label(doc, field)} 작성", bool((data.get(field) or "").strip()))
    if "min_items" in criteria:
        n = criteria["min_items"]
        cnt = len(data.get("items") or [])
        check(f"지출 내역 {n}건 이상 분리 입력", cnt >= n, f"입력 건수: {cnt}건")
    if criteria.get("attachment_required"):
        check("증빙/근거 파일 첨부", len(doc.attachments) > 0, f"첨부 {len(doc.attachments)}개")
    if "final_duty" in criteria:
        duty = Duty.query.filter_by(name=criteria["final_duty"]).first()
        approvals = [l for l in doc.lines if l.line_type == ApprovalLine.APPROVAL]
        top = max((l.approver.duty.level for l in approvals), default=0)
        check(f"최종 결재자 '{criteria['final_duty']}' 이상", duty and top >= duty.level)
    if "agreement_department" in criteria:
        dept = criteria["agreement_department"]
        check(f"'{dept}' 합의 지정",
              any(l.approver.department.name == dept for l in doc.lines
                  if l.line_type in (ApprovalLine.AGREEMENT, ApprovalLine.APPROVAL)))
    if criteria.get("ref_document_required"):
        ref = doc.ref_document
        check("승인된 품의서 연결", ref is not None and ref.status == Document.APPROVED,
              f"연결 문서: {ref.doc_no if ref else '없음'}")
    if criteria.get("debit_credit_balanced"):
        lines = data.get("lines") or []
        debit = sum(parse_int(r.get("amount")) or 0 for r in lines if r.get("side") == "차변")
        credit = sum(parse_int(r.get("amount")) or 0 for r in lines if r.get("side") == "대변")
        check("차변·대변 합계 일치", lines and debit == credit, f"차변 {debit:,} / 대변 {credit:,}")
    if "min_version" in criteria:
        n = criteria["min_version"]
        check("반려 후 재상신 완료", (doc.version or 1) >= n, f"현재 {doc.version}차 상신")

    # CONTRACT-01: 계약 조항 채점
    if "required_clauses" in criteria or "no_toxic_clauses" in criteria:
        clause_field = next((f for f in doc.form_template.schema.get("fields", [])
                             if f["type"] == "clauses"), None)
        selected = set(data.get(clause_field["name"]) or []) if clause_field else set()
        opt_map = {o["code"]: o for o in (clause_field or {}).get("options", [])}
        if "required_clauses" in criteria:
            req = criteria["required_clauses"]
            missing = [opt_map.get(c, {}).get("label", c) for c in req if c not in selected]
            check(f"필수 계약조항 {len(req)}개 모두 포함", not missing,
                  "누락: " + ", ".join(missing) if missing else "모든 필수 조항 포함")
        if criteria.get("no_toxic_clauses"):
            toxic_in = [opt_map[c]["label"] for c in selected
                        if opt_map.get(c, {}).get("kind") == "toxic"]
            check("독소 조항 미포함", not toxic_in,
                  "포함된 독소 조항: " + ", ".join(toxic_in) if toxic_in else "독소 조항 없음")
    return results


def field_label(doc, name):
    for f in doc.form_template.schema.get("fields", []):
        if f["name"] == name:
            return f["label"]
    return name


def score_attempt(attempt, doc):
    results = evaluate(attempt.scenario.criteria, doc)
    passed = sum(1 for r in results if r["passed"])
    attempt.score = round(passed / len(results) * 100) if results else 100
    attempt.result_detail = json.dumps(results, ensure_ascii=False)
    attempt.status = ScenarioAttempt.SUBMITTED
    attempt.submitted_at = datetime.now()
    attempt.submit_count = (attempt.submit_count or 0) + 1
    attempt.document_id = doc.id
    return attempt
