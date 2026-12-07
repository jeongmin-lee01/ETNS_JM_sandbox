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
