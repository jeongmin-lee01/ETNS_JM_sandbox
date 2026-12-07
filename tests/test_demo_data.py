from datetime import datetime

from app.models import Document, Notification, ScenarioAttempt, User, ValidationLog
from app.services.box_service import BOXES, box_query
from seeds.demo_data import seed_demo


def test_demo_data_fills_every_box(app):
    assert seed_demo() is True
    statuses = {d.status for d in Document.query.all()}
    assert statuses == {"DRAFT", "IN_PROGRESS", "APPROVED", "REJECTED", "WITHDRAWN"}

    for name in ("trainee1", "trainee2", "trainee3"):
        emp = User.query.filter_by(username=name).one().employee
        for box in BOXES:
            assert box_query(box, emp).count() > 0, f"{name} {box} 비어 있음"
    admin = User.query.filter_by(username="admin").one()
    assert box_query("pending", admin.employee).count() >= 2
    assert Notification.query.filter_by(user_id=admin.id).count() > 0
    assert ValidationLog.query.filter_by(level="ERROR").count() > 0
    assert ScenarioAttempt.query.filter(ScenarioAttempt.score.isnot(None)).count() >= 5
    # 가상 시계로 만든 시각이 미래가 아니어야 함
    assert all(d.created_at <= datetime.now() for d in Document.query.all())


def test_demo_data_runs_once(app):
    assert seed_demo() is True
    count = Document.query.count()
    assert seed_demo() is False
    assert Document.query.count() == count
