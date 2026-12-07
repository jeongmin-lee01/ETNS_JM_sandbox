import os

import click
from flask import Flask, render_template
from sqlalchemy import event
from sqlalchemy.engine import Engine

from config import Config
from .extensions import csrf, db, login_manager


@event.listens_for(Engine, "connect")
def _sqlite_pragmas(dbapi_conn, _record):
    """SQLite: WAL 모드(동시 읽기/쓰기 개선) + 외래키 활성화."""
    try:
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()
    except Exception:  # pragma: no cover - sqlite 외 DB
        pass


def create_app(config_class=Config):
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_object(config_class)
    os.makedirs(app.instance_path, exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)

    from . import models  # noqa: F401
    from .blueprints import admin, auth, boxes, documents, main, scenarios

    app.register_blueprint(auth.bp)
    app.register_blueprint(main.bp)
    app.register_blueprint(documents.bp)
    app.register_blueprint(boxes.bp)
    app.register_blueprint(scenarios.bp)
    app.register_blueprint(admin.bp)

    from .filters import register_filters
    register_filters(app)

    @app.context_processor
    def inject_globals():
        from flask_login import current_user
        from .services.box_service import sidebar_counts
        from .blueprints.auth import demo_login_enabled, demo_users
        if current_user.is_authenticated:
            return {"sidebar": sidebar_counts(current_user),
                    "demo_switch": demo_users() if demo_login_enabled() else []}
        return {"sidebar": {}, "demo_switch": []}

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
    def init_db(reset):
        """DB 테이블 생성 및 시드 데이터 입력."""
        from seeds.seed_data import seed_all
        if reset:
            db.drop_all()
        db.create_all()
        seed_all()
        click.echo("DB 초기화 완료")

    with app.app_context():
        db.create_all()
        from .models import User
        if not app.config.get("TESTING") and User.query.count() == 0:
            from seeds.seed_data import seed_all
            seed_all()

    return app
