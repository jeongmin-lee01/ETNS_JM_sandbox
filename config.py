import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{BASE_DIR / 'instance' / 'sandbox.db'}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = str(BASE_DIR / "uploads")
    MAX_CONTENT_LENGTH = 10 * 1024 * 1024  # 10MB
    ALLOWED_EXTENSIONS = {"pdf", "jpg", "jpeg", "png", "xlsx"}
    SESSION_COOKIE_HTTPONLY = True
    PER_PAGE = 20
    # 데모 빠른 로그인 버튼: "1"=켜기, "0"=끄기, 미설정=디버그 모드(run.py)일 때만 켜기.
    # 켜져 있어도 localhost 접속에서만 동작한다.
    DEMO_LOGIN = os.environ.get("DEMO_LOGIN")


class TestConfig(Config):
    TESTING = True
    SQLALCHEMY_DATABASE_URI = "sqlite:///:memory:"
    WTF_CSRF_ENABLED = False
