from app.extensions import db
from app.models import (
    ApprovalLine, Document, Employee, FormTemplate, Notification, Scenario, ScenarioAttempt, User,
)
from app.services.approval_line_service import recommend_line

from .conftest import expense_form, file_, login


def leader_of(team_name):
    return (Employee.query.join(Employee.department).filter_by(name=team_name)
            .filter(Employee.duty.has(level=2)).first())


def trainee(username="trainee1"):
    return User.query.filter_by(username=username).first()


def test_login_and_role_separation(client):
    assert login(client, "trainee1").status_code == 200
    assert client.get("/admin/").status_code == 403
    client.get("/logout")
    login(client, "admin", "admin1234")
    assert client.get("/admin/").status_code == 200


def test_admin_pages_render(client):
    login(client, "admin", "admin1234")
    for url in ["/admin/", "/admin/documents", "/admin/histories", "/admin/org", "/admin/org?dept=5",
                "/admin/positions", "/admin/authorities", "/admin/forms", "/admin/forms/1", "/admin/accounts",
                "/admin/rules", "/admin/scenarios", "/admin/scenarios/new", "/admin/scenarios/1/edit",
                "/admin/users", "/admin/reset", "/boxes/pending", "/org", "/documents/new?form=EXPENSE"]:
        assert client.get(url).status_code == 200, url


def test_recommend_line_by_amount(app):
    emp = trainee().employee
    exp = FormTemplate.query.filter_by(code="EXPENSE").first()
    specs, auth = recommend_line(emp, exp.id, 350_000)
    assert [e.duty.name for e, _ in specs] == ["팀장"]
    specs, auth = recommend_line(emp, exp.id, 5_000_000)
    assert [e.duty.name for e, _ in specs] == ["팀장", "본부장"]
    pro = FormTemplate.query.filter_by(code="PROPOSAL").first()
    specs, auth = recommend_line(emp, pro.id, 7_500_000)
    assert [(e.department.name, t) for e, t in specs][1] == ("재무팀", ApprovalLine.AGREEMENT)


def test_validation_blocks_submit(client):
    login(client, "trainee1")
    leader = leader_of("영업1팀")
    data = expense_form([(leader.id, "APPROVAL")], total="300000", action="submit")  # 합계 불일치, 첨부 없음
    r = client.post("/documents/save", data=data, content_type="multipart/form-data")
    body = r.get_data(as_text=True)
    assert "VAL-02" in body and "VAL-12" in body
    doc = Document.query.one()
    assert doc.status == Document.DRAFT


def test_authority_error_when_line_too_low(client):
    login(client, "trainee1")
    leader = leader_of("영업1팀")
    data = expense_form([(leader.id, "APPROVAL")], action="submit",
                        items__supply=["4545455"], items__vat=["454545"], total="5000000")
    data["attachments"] = file_()
    body = client.post("/documents/save", data=data, content_type="multipart/form-data").get_data(as_text=True)
    assert "VAL-04" in body


def test_submit_bot_approves_and_notifies(client):
    login(client, "trainee1")
    leader = leader_of("영업1팀")
    data = expense_form([(leader.id, "APPROVAL")], action="submit")
    data["attachments"] = file_()
    r = client.post("/documents/save", data=data, content_type="multipart/form-data", follow_redirects=True)
    assert r.status_code == 200
    doc = Document.query.one()
    assert doc.status == Document.APPROVED
    assert doc.doc_no.startswith("SAL1-EXP-")
    assert [h.action for h in doc.histories] == ["SUBMIT", "APPROVE"]
    msgs = [n.message for n in Notification.query.filter_by(user_id=trainee().id)]
    assert any("결재완료" in m for m in msgs)


def test_reject_and_resubmit_flow(client):
    """간이영수증(경고) → 엄격 봇 반려 → 재상신(v2) → 승인."""
    login(client, "trainee1")
    leader = leader_of("영업1팀")
    data = expense_form([(leader.id, "APPROVAL")], action="submit", acknowledge="1",
                        evidence_type="간이영수증", payment_method="현금", title="사무용품 구매",
                        items__description=["복사용지, 토너"], items__account=["815"],
                        items__supply=["48000"], items__vat=[""], total="48000")
    data["attachments"] = file_()
    client.post("/documents/save", data=data, content_type="multipart/form-data")
    v1 = Document.query.one()
    assert v1.status == Document.REJECTED
    assert "적격증빙" in v1.histories[-1].comment

    r = client.post(f"/documents/{v1.id}/resubmit", follow_redirects=True)
    assert r.status_code == 200
    v2 = Document.query.filter_by(parent_document_id=v1.id).one()
    assert v2.version == 2 and v2.status == Document.DRAFT and len(v2.attachments) == 1

    data2 = dict(data, doc_id=str(v2.id), evidence_type="현금영수증")
    data2.pop("attachments")
    data2.pop("acknowledge")
    client.post("/documents/save", data=data2, content_type="multipart/form-data")
    db.session.refresh(v2)
    assert v2.status == Document.APPROVED
    assert v2.histories[0].action == "RESUBMIT"


def test_human_approver_flow_and_permissions(client):
    """trainee2를 결재자로 지정하면 사람이 직접 승인/반려."""
    login(client, "trainee1")
    t2 = trainee("trainee2").employee
    leader = leader_of("영업1팀")
    data = expense_form([(t2.id, "APPROVAL"), (leader.id, "APPROVAL")], action="submit")
    data["attachments"] = file_()
    client.post("/documents/save", data=data, content_type="multipart/form-data")
    doc = Document.query.one()
    # trainee2는 사원(rank 1) → 결재선 순서는 OK (같은 직급), 진행중
    assert doc.status == Document.IN_PROGRESS
    # trainee1이 결재 시도 → 차례 아님
    r = client.post(f"/documents/{doc.id}/approve", follow_redirects=True)
    assert "차례가 아닙니다" in r.get_data(as_text=True)
    client.get("/logout")

    login(client, "trainee2")
    assert client.get("/boxes/pending").get_data(as_text=True).count(doc.title) == 1
    r = client.post(f"/documents/{doc.id}/reject", data={"comment": ""}, follow_redirects=True)
    assert "반려 사유" in r.get_data(as_text=True)
    client.post(f"/documents/{doc.id}/approve", data={"comment": "확인"})
    db.session.refresh(doc)
    assert doc.status == Document.APPROVED  # 다음 결재자(가상 팀장) 봇 승인


def test_withdraw_before_read(client):
    login(client, "trainee1")
    t2 = trainee("trainee2").employee
    leader = leader_of("영업1팀")
    data = expense_form([(t2.id, "APPROVAL"), (leader.id, "APPROVAL")], action="submit")
    data["attachments"] = file_()
    client.post("/documents/save", data=data, content_type="multipart/form-data")
    doc = Document.query.one()
    client.post(f"/documents/{doc.id}/withdraw")
    db.session.refresh(doc)
    assert doc.status == Document.WITHDRAWN


def test_outsider_cannot_view(client):
    login(client, "trainee1")
    leader = leader_of("영업1팀")
    data = expense_form([(leader.id, "APPROVAL")], action="save")
    client.post("/documents/save", data=data, content_type="multipart/form-data")
    doc = Document.query.one()
    client.get("/logout")
    login(client, "trainee3")
    assert client.get(f"/documents/{doc.id}").status_code == 403


def test_scenario_scoring(client):
    login(client, "trainee1")
    s = Scenario.query.filter_by(sort_order=1).one()
    r = client.post(f"/scenarios/{s.id}/start")
    attempt = ScenarioAttempt.query.one()
    assert f"attempt={attempt.id}" in r.headers["Location"]
    leader = leader_of("영업1팀")
    data = expense_form([(leader.id, "APPROVAL")], action="submit", attempt_id=str(attempt.id))
    data["attachments"] = file_()
    client.post("/documents/save", data=data, content_type="multipart/form-data")
    db.session.refresh(attempt)
    assert attempt.score == 100
    assert attempt.status == ScenarioAttempt.COMPLETED
    admin = User.query.filter_by(username="admin").one()
    assert Notification.query.filter_by(user_id=admin.id, type="SCENARIO_SUBMIT").count() == 1


def test_voucher_debit_credit(client):
    login(client, "trainee1")
    leader = leader_of("영업1팀")
    data = {
        "form_code": "VOUCHER", "title": "지급 전표", "voucher_date": expense_form([])["expense_date"],
        "summary": "노트북 대금", "lines__side": ["차변", "대변"], "lines__account": ["212", "103"],
        "lines__amount": ["1000", "900"], "lines__memo": ["", ""],
        "line_emp": [str(leader.id)], "line_type": ["APPROVAL"], "action": "submit",
    }
    body = client.post("/documents/save", data=data, content_type="multipart/form-data").get_data(as_text=True)
    assert "VAL-03" in body and "VAL-13" in body


def test_api_validate(client):
    login(client, "trainee1")
    leader = leader_of("영업1팀")
    data = expense_form([(leader.id, "APPROVAL")], attachment_count="1",
                        items__description=["택시비"], items__account=["811"])
    r = client.post("/api/documents/validate", data=data)
    codes = [i["code"] for i in r.get_json()["issues"]]
    assert "VAL-08" in codes
