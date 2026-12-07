from flask import Blueprint, flash, redirect, render_template, url_for
from flask_login import current_user

from ..extensions import db
from ..models import Document, Scenario, ScenarioAttempt
from . import employee_required

bp = Blueprint("scenarios", __name__)


@bp.route("/scenarios")
@employee_required
def index():
    scenarios = Scenario.query.filter_by(is_active=True).order_by(Scenario.sort_order).all()
    attempts = {a.scenario_id: a for a in ScenarioAttempt.query.filter_by(user_id=current_user.id)}
    return render_template("scenarios/index.html", scenarios=scenarios, attempts=attempts)


@bp.route("/scenarios/<int:sid>")
@employee_required
def detail(sid):
    scenario = Scenario.query.filter_by(id=sid, is_active=True).first_or_404()
    attempt = ScenarioAttempt.query.filter_by(scenario_id=sid, user_id=current_user.id).first()
    return render_template("scenarios/detail.html", scenario=scenario, attempt=attempt)


@bp.route("/scenarios/<int:sid>/start", methods=["POST"])
@employee_required
def start(sid):
    scenario = Scenario.query.filter_by(id=sid, is_active=True).first_or_404()
    attempt = ScenarioAttempt.query.filter_by(scenario_id=sid, user_id=current_user.id).first()
    if attempt is None:
        attempt = ScenarioAttempt(scenario_id=sid, user_id=current_user.id)
        db.session.add(attempt)
        db.session.commit()
    doc = attempt.document
    if doc is None:
        return redirect(url_for("documents.new", form=scenario.form_template.code, attempt=attempt.id))
    if doc.status == Document.DRAFT:
        return redirect(url_for("documents.edit", doc_id=doc.id))
    return redirect(url_for("documents.detail", doc_id=doc.id))


@bp.route("/scenarios/<int:sid>/retry", methods=["POST"])
@employee_required
def retry(sid):
    """시나리오 처음부터 다시 하기 (기존 문서는 보존, 시도 기록만 초기화)."""
    attempt = ScenarioAttempt.query.filter_by(scenario_id=sid, user_id=current_user.id).first_or_404()
    Document.query.filter_by(scenario_attempt_id=attempt.id).update({"scenario_attempt_id": None})
    db.session.delete(attempt)
    db.session.commit()
    flash("시나리오를 초기화했습니다. 다시 시작하세요.", "info")
    return redirect(url_for("scenarios.detail", sid=sid))


@bp.route("/my-results")
@employee_required
def my_results():
    attempts = (ScenarioAttempt.query.filter_by(user_id=current_user.id)
                .join(Scenario).order_by(Scenario.sort_order).all())
    return render_template("scenarios/results.html", attempts=attempts)
