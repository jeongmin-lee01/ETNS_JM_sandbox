from app.models import User

from .conftest import login


def _uid(name):
    return User.query.filter_by(username=name).one().id


def test_demo_buttons_shown_and_login_when_enabled(app, client):
    app.config["DEMO_LOGIN"] = "1"
    body = client.get("/login").get_data(as_text=True)
    assert "데모 빠른 로그인" in body
    for name in ("관리자", "김신입", "이주니", "박새내"):
        assert name in body
    r = client.post(f"/login/demo/{_uid('admin')}")
    assert r.status_code == 302
    assert client.get("/admin/").status_code == 200
    # 로그인 상태에서 다른 계정으로 바로 전환
    client.post(f"/login/demo/{_uid('trainee2')}")
    assert client.get("/admin/").status_code == 403
    assert "이주니" in client.get("/").get_data(as_text=True)


def test_demo_disabled(app, client):
    app.config["DEMO_LOGIN"] = "0"
    assert "데모 빠른 로그인" not in client.get("/login").get_data(as_text=True)
    assert client.post(f"/login/demo/{_uid('admin')}").status_code == 404


def test_demo_blocked_from_remote_address(app, client):
    app.config["DEMO_LOGIN"] = "1"
    remote = {"REMOTE_ADDR": "192.168.0.50"}
    assert "데모 빠른 로그인" not in client.get("/login", environ_base=remote).get_data(as_text=True)
    assert client.post(f"/login/demo/{_uid('admin')}", environ_base=remote).status_code == 404


def test_password_login_still_works(app, client):
    app.config["DEMO_LOGIN"] = "1"
    login(client, "trainee1")
    assert "김신입" in client.get("/").get_data(as_text=True)


def test_inactive_user_hidden(app, client):
    from app.extensions import db
    app.config["DEMO_LOGIN"] = "1"
    u = User.query.filter_by(username="trainee3").one()
    u.is_active_flag = False
    db.session.commit()
    assert "박새내" not in client.get("/login").get_data(as_text=True)
    assert client.post(f"/login/demo/{u.id}").status_code == 404


# ---------------------------------------------------------------- 공개 데모 (DEMO_LOGIN=public)
REMOTE = {"REMOTE_ADDR": "203.0.113.7"}


def test_public_demo_buttons_from_remote(app, client):
    app.config["DEMO_LOGIN"] = "public"
    body = client.get("/login", environ_base=REMOTE).get_data(as_text=True)
    assert "데모 빠른 로그인" in body and "공개 시연용" in body
    for name in ("관리자", "김신입", "이주니", "박새내"):
        assert name in body
    assert client.post(f"/login/demo/{_uid('admin')}", environ_base=REMOTE).status_code == 302
    assert client.get("/admin/", environ_base=REMOTE).status_code == 200


def test_public_demo_blocks_settings_and_accounts(app, client):
    app.config["DEMO_LOGIN"] = "public"
    client.post(f"/login/demo/{_uid('admin')}", environ_base=REMOTE)
    trainee = User.query.filter_by(username="trainee3").one()
    r = client.post("/admin/users", data={"op": "toggle", "user_id": trainee.id},
                    environ_base=REMOTE, follow_redirects=True)
    assert "공개 데모에서는" in r.get_data(as_text=True)
    assert User.query.filter_by(username="trainee3").one().is_active_flag is True
    assert client.post("/admin/reset", data={"scope": "all"}, environ_base=REMOTE).status_code == 302
    assert client.post("/password", data={"current": "x", "new": "y", "confirm": "y"},
                       environ_base=REMOTE).status_code == 302
    # 화면 조회는 가능
    assert client.get("/admin/users", environ_base=REMOTE).status_code == 200


def test_public_demo_allows_document_workflow(app, client):
    from .conftest import expense_form, file_
    from app.models import Document, Employee
    app.config["DEMO_LOGIN"] = "public"
    client.post(f"/login/demo/{_uid('trainee1')}", environ_base=REMOTE)
    leader = next(e for e in Employee.query.all()
                  if e.department.code == "SAL1" and e.duty.level == 2)
    data = expense_form([(leader.id, "APPROVAL")], action="draft")
    data["attachments"] = file_()
    client.post("/documents/save", data=data, environ_base=REMOTE, content_type="multipart/form-data")
    assert Document.query.filter_by(title="영업1팀 회식비 정산").count() == 1


def test_non_public_mode_not_affected(app, client):
    app.config["DEMO_LOGIN"] = "1"
    login(client, "admin", "admin1234")
    r = client.post("/admin/users", data={"op": "noop"}, follow_redirects=True)
    assert "공개 데모에서는" not in r.get_data(as_text=True)
