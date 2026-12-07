import io
import sys
from datetime import date
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app import create_app  # noqa: E402
from config import TestConfig  # noqa: E402
from seeds.seed_data import seed_all  # noqa: E402


@pytest.fixture
def app(tmp_path):
    class Cfg(TestConfig):
        UPLOAD_FOLDER = str(tmp_path / "uploads")
    app = create_app(Cfg)
    with app.app_context():
        seed_all()
        yield app


@pytest.fixture
def client(app):
    return app.test_client()


def login(client, username, password="test1234"):
    return client.post("/login", data={"username": username, "password": password}, follow_redirects=True)


def file_(name="receipt.png"):
    return (io.BytesIO(b"\x89PNG fake image"), name)


TODAY = date.today().isoformat()


def expense_form(lines, **over):
    """지출결의서 폼 데이터. lines: [(emp_id, type)]"""
    data = {
        "form_code": "EXPENSE", "title": "영업1팀 회식비 정산", "expense_date": TODAY,
        "payment_method": "법인카드", "evidence_type": "카드영수증",
        "items__description": ["분기 마감 회식"], "items__account": ["811"],
        "items__supply": ["318182"], "items__vat": ["31818"], "items__vendor": ["한우마을"],
        "total": "350000", "note": "",
        "line_emp": [str(e) for e, _ in lines], "line_type": [t for _, t in lines],
    }
    data.update(over)
    return data
