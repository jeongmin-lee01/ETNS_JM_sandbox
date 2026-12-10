from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..extensions import db
from ..models import User

bp = Blueprint("auth", __name__)

LOCAL_ADDRS = {"127.0.0.1", "::1", "localhost"}

# 공개 데모에서 막는 기능 (POST만 차단, 화면 조회는 가능): 설정 변경, 계정 변경, 데이터 초기화
PUBLIC_DEMO_BLOCKED = {
    "auth.change_password",
    "admin.users", "admin.reset",
    "admin.org", "admin.positions", "admin.authorities", "admin.forms", "admin.form_edit",
    "admin.accounts", "admin.rules", "admin.scenario_edit",
    "admin.onb_create", "admin.onb_meta", "admin.onb_delete", "admin.onb_section_edit",
    "admin.onb_section_delete", "admin.onb_section_move",
}


def public_demo():
    """DEMO_LOGIN=public: 누구나 빠른 로그인 버튼을 쓸 수 있는 공개 시연 모드."""
    return current_app.config.get("DEMO_LOGIN") == "public"


def demo_login_enabled():
    """데모 빠른 로그인 사용 가능 여부.

    - DEMO_LOGIN=public : 어디서 접속하든 켬 (공개 시연용, 설정·계정 변경은 차단)
    - DEMO_LOGIN=1 / 0  : 켬 / 끔 (localhost 접속만 허용)
    - 미설정            : 디버그 모드(run.py)에서만 켬 (localhost 접속만 허용)
    """
    if public_demo():
        return True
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
