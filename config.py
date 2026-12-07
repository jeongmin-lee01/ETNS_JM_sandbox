import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Vercel 서버리스 환경에서는 /tmp만 쓸 수 있다 (인스턴스가 바뀌면 초기화됨).
ON_VERCEL = bool(os.environ.get("VERCEL"))
TMP_DIR = Path(tempfile.gettempdir())
DATA_DIR = TMP_DIR if ON_VERCEL else BASE_DIR / "instance"


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get(
        "DATABASE_URL", f"sqlite:///{(DATA_DIR / 'sandbox.db').as_posix()}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    UPLOAD_FOLDER = str(TMP_DIR / "uploads" if ON_VERCEL else BASE_DIR / "uploads")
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
