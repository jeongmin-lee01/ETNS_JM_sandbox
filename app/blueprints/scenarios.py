import json

from flask import Blueprint, abort, flash, redirect, render_template, url_for
from flask_login import current_user

from ..extensions import db
from ..models import Cycle, CycleTemplate, Document, FormTemplate, Scenario, ScenarioAttempt
from . import employee_required

bp = Blueprint("scenarios", __name__)

CONTRACT_FORMS = ("NDA", "SERVICE")


def _cycle_lock_map(cycle, attempts):
    """사이클 단계별 잠금 여부. 이전 단계가 COMPLETED여야 다음 단계가 열린다."""
    locked = {}
    prev_done = True
    for s in cycle.scenarios:
        locked[s.id] = not prev_done
        a = attempts.get(s.id)
        prev_done = bool(a and a.status == ScenarioAttempt.COMPLETED)
    return locked


def _cycle_step_hints(cycle):
    """사이클 템플릿의 day_hint를 cycle_order → 문자열로 매핑."""
    if not cycle.template_code:
        return {}
    tpl = CycleTemplate.query.filter_by(code=cycle.template_code).first()
    if not tpl:
        return {}
    try:
        steps = json.loads(tpl.steps_json or "[]")
    except (TypeError, ValueError):
        return {}
    return {step.get("order"): step.get("day_hint", "") for step in steps if step.get("day_hint")}


@bp.route("/scenarios")
@employee_required
def index():
    base = (Scenario.query.filter_by(is_active=True)
            .filter(Scenario.cycle_id.is_(None))
            .order_by(Scenario.sort_order).all())
    contract_scenarios = [s for s in base if s.form_template.code in CONTRACT_FORMS]
    scenarios = [s for s in base if s.form_template.code not in CONTRACT_FORMS]
    attempts = {a.scenario_id: a for a in ScenarioAttempt.query.filter_by(user_id=current_user.id)}
    cycles = Cycle.query.filter_by(is_active=True).order_by(Cycle.created_at.desc()).all()
    cycle_locks = {c.id: _cycle_lock_map(c, attempts) for c in cycles}
    cycle_hints = {c.id: _cycle_step_hints(c) for c in cycles}
    return render_template("scenarios/index.html", scenarios=scenarios,
                           contract_scenarios=contract_scenarios, attempts=attempts,
                           cycles=cycles, cycle_locks=cycle_locks, cycle_hints=cycle_hints)


@bp.route("/scenarios/<int:sid>")
@employee_required
def detail(sid):
    scenario = Scenario.query.filter_by(id=sid, is_active=True).first_or_404()
    if scenario.cycle_id:
        attempts = {a.scenario_id: a for a in ScenarioAttempt.query.filter_by(user_id=current_user.id)}
        locks = _cycle_lock_map(scenario.cycle, attempts)
        if locks.get(scenario.id):
            flash("이전 단계를 완료한 뒤 이 단계를 시작할 수 있습니다.", "warning")
            return redirect(url_for("scenarios.index"))
    attempt = ScenarioAttempt.query.filter_by(scenario_id=sid, user_id=current_user.id).first()
    return render_template("scenarios/detail.html", scenario=scenario, attempt=attempt)


@bp.route("/scenarios/<int:sid>/start", methods=["POST"])
@employee_required
def start(sid):
    scenario = Scenario.query.filter_by(id=sid, is_active=True).first_or_404()
    if scenario.cycle_id:
        attempts = {a.scenario_id: a for a in ScenarioAttempt.query.filter_by(user_id=current_user.id)}
        if _cycle_lock_map(scenario.cycle, attempts).get(scenario.id):
            flash("이전 단계를 완료한 뒤 이 단계를 시작할 수 있습니다.", "warning")
            return redirect(url_for("scenarios.index"))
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
