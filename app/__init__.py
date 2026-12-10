import os

import click
from flask import Flask, render_template
from sqlalchemy import event
from sqlalchemy.engine import Engine

from config import ON_VERCEL, TMP_DIR, Config
from .extensions import csrf, db, login_manager


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):
    """SQLite: WAL 모드(동시 읽기/쓰기 개선) + 외래키 활성화. Postgres 연결에는 적용하지 않는다."""
    if not type(dbapi_conn).__module__.startswith("sqlite3"):
        return
    cur = dbapi_conn.cursor()
    cur.execute("PRAGMA journal_mode=WAL")
    cur.execute("PRAGMA foreign_keys=ON")
    cur.close()


def enable_row_level_security():
    """Postgres(Supabase): 앱 테이블의 RLS를 켠다.

    Supabase는 public 스키마 테이블을 웹 API(anon 키)로 공개하는데, RLS를 켜고
    허용 정책을 두지 않으면 그 경로가 막힌다. 앱은 테이블 소유자(postgres)로
    직접 접속하므로 RLS의 영향을 받지 않는다. 이미 켜진 테이블은 건드리지 않는다.
    """
    if db.engine.dialect.name != "postgresql":
        return []
    from sqlalchemy import text
    names = [t.name for t in db.metadata.sorted_tables]
    with db.engine.begin() as conn:
        off = conn.execute(text(
            "select tablename from pg_tables where schemaname = 'public' "
            "and not rowsecurity and tablename = any(:names)"), {"names": names}).scalars().all()
        for name in off:
            conn.execute(text(f'alter table public."{name}" enable row level security'))
    return off


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True,
                instance_path=str(TMP_DIR / "instance") if ON_VERCEL else None)
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from . import models  # noqa: F401
    from .blueprints import admin, auth, boxes, documents, main, onboarding, scenarios

    app.register_blueprint(auth.bp)
    app.register_blueprint(main.bp)
    app.register_blueprint(documents.bp)
    app.register_blueprint(boxes.bp)
    app.register_blueprint(scenarios.bp)
    app.register_blueprint(onboarding.bp)
    app.register_blueprint(admin.bp)

    from .filters import register_filters
    register_filters(app)

    @app.context_processor
    def inject_globals():
        from flask_login import current_user
        from .services.box_service import sidebar_counts
        from .blueprints.auth import demo_login_enabled, demo_users, public_demo
        if current_user.is_authenticated:
            from .models import OnbDoc
            onb_docs = OnbDoc.query.order_by(OnbDoc.sort_order, OnbDoc.id).all()
            return {"sidebar": sidebar_counts(current_user), "public_demo": public_demo(),
                    "demo_switch": demo_users() if demo_login_enabled() else [], "onb_docs": onb_docs}
        return {"sidebar": {}, "demo_switch": [], "public_demo": public_demo(), "onb_docs": []}

    @app.before_request
    def public_demo_guard():
        """공개 데모에서는 설정·계정 변경 요청을 막고 같은 화면으로 돌려보낸다."""
        from flask import flash, redirect, request
        from .blueprints.auth import PUBLIC_DEMO_BLOCKED, public_demo
        if request.method == "POST" and request.endpoint in PUBLIC_DEMO_BLOCKED and public_demo():
            flash("공개 데모에서는 설정·계정 변경과 데이터 초기화를 할 수 없습니다. "
                  "문서 작성과 결재는 자유롭게 체험하세요.", "warning")
            return redirect(request.path)

    @app.errorhandler(403)
    def forbidden(_e):
        return render_template("error.html", code=403, message="접근 권한이 없습니다."), 403

    @app.errorhandler(404)
    def not_found(_e):
        return render_template("error.html", code=404, message="페이지를 찾을 수 없습니다."), 404

    @app.errorhandler(413)
    def too_large(_e):
        return render_template("error.html", code=413, message="첨부파일은 10MB 이하만 가능합니다."), 413

    @app.cli.command("init-db")
    @click.option("--reset", is_flag=True, help="기존 DB를 삭제하고 다시 생성")
    @click.option("--no-demo", is_flag=True, help="시연용 더미 문서·알림 없이 기본 데이터만 입력")
    def init_db(reset, no_demo):
        """DB 테이블 생성 및 시드 데이터 입력."""
        from seeds.demo_data import describe, seed_demo
        from seeds.seed_data import seed_all
        if reset:
            db.drop_all()
        db.create_all()
        rls = enable_row_level_security()
        if rls:
            click.echo(f"RLS 활성화: {len(rls)}개 테이블")
        seed_all()
        from seeds.onboarding_content import ensure_onboarding_docs
        ensure_onboarding_docs()
        if not no_demo and seed_demo():
            click.echo(f"더미 데이터 입력: {describe()}")
        click.echo("DB 초기화 완료")

    with app.app_context():
        db.create_all()
        enable_row_level_security()
        from seeds.onboarding_content import ensure_onboarding_docs
        ensure_onboarding_docs()
        from .models import User
        if not app.config.get("TESTING") and User.query.count() == 0:
            from seeds.demo_data import seed_demo
            from seeds.seed_data import seed_all
            seed_all()
            seed_demo()

    return app
