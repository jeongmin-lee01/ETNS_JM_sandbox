from app.extensions import db
from app.models import OnbDoc, OnbSection

from .conftest import login


def test_manual_and_handover_render_from_db(client):
    login(client, "trainee1")
    manual = client.get("/onboarding/manual").get_data(as_text=True)
    assert "회사 소개" in manual and "ETNERS" in manual and "2001년 8월" in manual
    assert "공개 자료" not in manual            # 삭제 요청한 안내 박스
    assert "결재 권한 매트릭스" in manual and "내 메모장" in manual
    handover = client.get("/onboarding/handover").get_data(as_text=True)
    assert "주요 거래처" in handover and "한우마을" in handover


def test_admin_can_edit_section_and_trainee_sees_it(client):
    login(client, "admin", "admin1234")
    doc = OnbDoc.query.filter_by(slug="manual").one()
    sec = doc.sections[0]
    r = client.post(f"/admin/onboarding/manual/sections/{sec.id}",
                    data={"title": "① 회사 소개", "block": "", "body": "수정된 소개 **굵게** <script>x</script>"})
    assert r.status_code == 302
    client.get("/logout")
    login(client, "trainee1")
    html = client.get("/onboarding/manual").get_data(as_text=True)
    assert "수정된 소개 <strong>굵게</strong>" in html
    assert "<script>x</script>" not in html      # HTML은 이스케이프


def test_trainee_cannot_open_admin_onboarding_pages(client):
    login(client, "trainee1")
    assert client.get("/admin/onboarding").status_code == 403
    assert client.post("/admin/onboarding/create", data={"op": "hr"}).status_code == 403


def test_hr_template_is_private_until_published(client):
    login(client, "admin", "admin1234")
    r = client.post("/admin/onboarding/create", data={"op": "hr"})
    assert r.status_code == 302
    doc = OnbDoc.query.filter_by(slug="hr").one()
    assert doc.is_published is False and len(doc.sections) == 7
    client.get("/logout")
    login(client, "trainee1")
    assert client.get("/onboarding/docs/hr").status_code == 404
    assert "인사 매뉴얼" not in client.get("/").get_data(as_text=True)
    client.get("/logout")
    login(client, "admin", "admin1234")
    client.post("/admin/onboarding/hr/meta", data={"title": "인사 매뉴얼", "description": "d", "is_published": "on"})
    client.get("/logout")
    login(client, "trainee1")
    page = client.get("/onboarding/docs/hr")
    assert page.status_code == 200 and "근무 시간" in page.get_data(as_text=True)
    assert "인사 매뉴얼" in client.get("/").get_data(as_text=True)   # 사이드바 노출


def test_section_move_delete_and_system_doc_protected(client):
    login(client, "admin", "admin1234")
    doc = OnbDoc.query.filter_by(slug="handover").one()
    first, second = doc.sections[0], doc.sections[1]
    client.post(f"/admin/onboarding/handover/sections/{first.id}/move", data={"dir": "down"})
    db.session.expire_all()
    assert db.session.get(OnbSection, first.id).sort_order > db.session.get(OnbSection, second.id).sort_order
    n = len(doc.sections)
    client.post(f"/admin/onboarding/handover/sections/{second.id}/delete")
    db.session.expire_all()
    assert OnbSection.query.filter_by(doc_id=doc.id).count() == n - 1
    client.post("/admin/onboarding/handover/delete")
    assert OnbDoc.query.filter_by(slug="handover").first() is not None
