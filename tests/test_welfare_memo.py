from .conftest import login


def test_memo_saves_per_user(client):
    login(client, "trainee1")
    assert "내 메모장" in client.get("/onboarding/manual").get_data(as_text=True)
    r = client.post("/onboarding/memo", data={"content": "첫 메모 내용"}, follow_redirects=True)
    assert "첫 메모 내용" in r.get_data(as_text=True)
    client.post("/onboarding/memo", data={"content": "수정된 메모"})
    html = client.get("/onboarding/manual").get_data(as_text=True)
    assert "수정된 메모" in html and "첫 메모 내용" not in html
    client.get("/logout")
    login(client, "trainee2")
    assert "수정된 메모" not in client.get("/onboarding/manual").get_data(as_text=True)


def test_home_has_welfare_book_popup(client):
    login(client, "trainee1")
    html = client.get("/").get_data(as_text=True)
    assert 'id="welfareBookModal"' in html and 'data-bs-target="#welfareBookModal"' in html
    assert "12월 복리후생비" in html and "연 7만 원 한도" in html and "Utopia" in html
    assert client.get("/onboarding/welfare/book").status_code == 404
    assert client.get("/static/img/welfare_book_card.png").status_code == 200


def test_handover_has_its_own_memo(client):
    login(client, "trainee1")
    assert "내 메모장" in client.get("/onboarding/handover").get_data(as_text=True)
    client.post("/onboarding/memo", data={"slug": "handover", "content": "인계 메모 A"})
    client.post("/onboarding/memo", data={"slug": "manual", "content": "매뉴얼 메모 B"})
    handover = client.get("/onboarding/handover").get_data(as_text=True)
    manual = client.get("/onboarding/manual").get_data(as_text=True)
    assert "인계 메모 A" in handover and "매뉴얼 메모 B" not in handover
    assert "매뉴얼 메모 B" in manual and "인계 메모 A" not in manual
    assert client.post("/onboarding/memo", data={"slug": "hr", "content": "x"}).status_code == 400
