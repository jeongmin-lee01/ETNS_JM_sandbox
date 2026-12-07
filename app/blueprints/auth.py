from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User

bp = Blueprint("auth", __name__)

LOCAL_ADDRS = {"127.0.0.1", "::1", "localhost"}


def demo_login_enabled():
    """데모 빠른 로그인 사용 가능 여부.

    DEMO_LOGIN=1/0 으로 강제할 수 있고, 미설정이면 디버그 모드(run.py)에서만 켠다.
    켜져 있어도 이 PC(localhost)에서 접속한 요청만 허용한다.
    """
    flag = current_app.config.get("DEMO_LOGIN")
    enabled = flag == "1" if flag in ("0", "1") else current_app.debug
    return enabled and request.remote_addr in LOCAL_ADDRS


def demo_users():
    users = User.query.filter_by(is_active_flag=True).all()
    # 관리자 먼저, 그다음 아이디 순
    return sorted(users, key=lambda u: (not u.is_admin, u.username))


@bp.route("/login/demo/<int:user_id>", methods=["POST"])
def demo_login(user_id):
    if not demo_login_enabled():
        abort(404)
    user = db.session.get(User, user_id)
    if user is None or not user.is_active:
        abort(404)
    if current_user.is_authenticated:
        logout_user()
    login_user(user)
    return redirect(url_for("main.home"))


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.home"))
    if request.method == "POST":
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        user = User.query.filter_by(username=username).first()
        if user and user.is_active and user.check_password(password):
            login_user(user)
            nxt = request.args.get("next")
            if nxt and nxt.startswith("/") and not nxt.startswith("//"):
                return redirect(nxt)
            return redirect(url_for("main.home"))
        flash("아이디 또는 비밀번호가 올바르지 않습니다.", "danger")
    demo = demo_users() if demo_login_enabled() else []
    return render_template("auth/login.html", demo_users=demo)


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("로그아웃되었습니다.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/password", methods=["GET", "POST"])
@login_required
def change_password():
    if request.method == "POST":
        current = request.form.get("current") or ""
        new = request.form.get("new") or ""
        confirm = request.form.get("confirm") or ""
        if not current_user.check_password(current):
            flash("현재 비밀번호가 올바르지 않습니다.", "danger")
        elif len(new) < 8:
            flash("새 비밀번호는 8자 이상이어야 합니다.", "danger")
        elif new != confirm:
            flash("새 비밀번호가 일치하지 않습니다.", "danger")
        else:
            current_user.set_password(new)
            db.session.commit()
            flash("비밀번호가 변경되었습니다.", "success")
            return redirect(url_for("main.home"))
    return render_template("auth/password.html")
