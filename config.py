import os
import tempfile
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent

# Vercel 서버리스 환경에서는 /tmp만 쓸 수 있다 (인스턴스가 바뀌면 초기화됨).
ON_VERCEL = bool(os.environ.get("VERCEL"))
TMP_DIR = Path(tempfile.gettempdir())
DATA_DIR = TMP_DIR if ON_VERCEL else BASE_DIR / "instance"


# Vercel의 Supabase 연동은 DATABASE_URL 대신 POSTGRES_URL 등의 이름으로 환경변수를 넣어 준다.
_DB_ENV_NAMES = ("DATABASE_URL", "POSTGRES_URL", "POSTGRES_PRISMA_URL", "POSTGRES_URL_NON_POOLING")


def _clean_query(url):
    """연동이 붙이는 `supa=` 같은 libpq가 모르는 쿼리 파라미터를 제거한다."""
    from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
    parts = urlsplit(url)
    if not parts.query:
        return url
    kept = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if k != "supa"]
    return urlunsplit(parts._replace(query=urlencode(kept)))


def _database_url():
    """DATABASE_URL(없으면 Vercel-Supabase 연동의 POSTGRES_URL 등)이 있으면 사용, 없으면 로컬 SQLite."""
    url = next((v for v in (os.environ.get(n, "").strip() for n in _DB_ENV_NAMES) if v), "")
    if not url:
        return f"sqlite:///{(DATA_DIR / 'sandbox.db').as_posix()}"
    url = _clean_query(url)
    # Supabase가 주는 postgres:// · postgresql:// 주소를 psycopg(v3) 드라이버로 연결
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


def _engine_options(url):
    if not url.startswith("postgresql"):
        return {}
    from sqlalchemy.pool import NullPool
    return {
        # 끊긴 연결 자동 감지
        "pool_pre_ping": True,
        # Supabase 풀러(transaction 모드, 6543)는 prepared statement를 지원하지 않음
        "connect_args": {"prepare_threshold": None},
        # 서버리스(Vercel)에서는 요청마다 연결을 닫아 풀러 연결 수를 아낀다
        **({"poolclass": NullPool} if ON_VERCEL else {}),
    }


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")
    SQLALCHEMY_DATABASE_URI = _database_url()
    SQLALCHEMY_ENGINE_OPTIONS = _engine_options(SQLALCHEMY_DATABASE_URI)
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
    SQLALCHEMY_ENGINE_OPTIONS = {}
    WTF_CSRF_ENABLED = False
