import csv
import io
import json
from datetime import datetime, timedelta

from flask import Blueprint, abort, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user
from sqlalchemy import func

from ..extensions import db
from ..models import (
    AccountCode, AdminAuditLog, ApprovalAuthority, ApprovalHistory, ApprovalLine, Attachment,
    Cycle, CycleTemplate, Department, Document, Duty, Employee, FormTemplate, Notification,
    OnbDoc, OnbSection, Position, QuizAnswer, QuizAttempt, QuizQuestion, QuizSet, Scenario,
    ScenarioAttempt,
    User, ValidationLog, ValidationRule,
)
from ..services import ai_quiz_service
from ..services import approval_service as apv
from ..services import notification_service as noti
from ..services.box_service import apply_filters
from ..services.doc_service import parse_int
from . import admin_required

bp = Blueprint("admin", __name__, url_prefix="/admin")


def audit(action):
    db.session.add(AdminAuditLog(user_id=current_user.id, action=action[:250]))


def trainees():
    return User.query.filter_by(role=User.ROLE_TRAINEE).order_by(User.username).all()


# ---------------------------------------------------------------- 대시보드
@bp.route("/")
@admin_required
def dashboard():
    noti.check_delays()
    today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    users = trainees()
    scenarios = Scenario.query.filter_by(is_active=True).order_by(Scenario.sort_order).all()
    avg_score = db.session.query(func.avg(ScenarioAttempt.score)).filter(ScenarioAttempt.score.isnot(None)).scalar()
    cards = {
        "trainees": len(users),
        "today_submitted": Document.query.filter(Document.submitted_at >= today).count(),
        "in_progress": Document.query.filter_by(status=Document.IN_PROGRESS).count(),
        "avg_score": round(avg_score) if avg_score is not None else "-",
    }
    top_errors = (db.session.query(ValidationLog.rule_code, ValidationRule.name, func.count(ValidationLog.id))
                  .join(ValidationRule, ValidationRule.code == ValidationLog.rule_code)
                  .group_by(ValidationLog.rule_code, ValidationRule.name)
                  .order_by(func.count(ValidationLog.id).desc()).limit(10).all())
    # 시나리오별 소요시간 분포: 개별 시도(교육자, 소요분) + 평균
    scenario_times = []
    attempt_rows = (db.session.query(Scenario, User, ScenarioAttempt.started_at, ScenarioAttempt.submitted_at)
                    .join(ScenarioAttempt, ScenarioAttempt.scenario_id == Scenario.id)
                    .join(User, User.id == ScenarioAttempt.user_id)
                    .filter(ScenarioAttempt.submitted_at.isnot(None),
                            ScenarioAttempt.started_at.isnot(None),
                            Scenario.is_active.is_(True)).all())
    buckets = {}
    for sc, u, started, submitted in attempt_rows:
        mins = (submitted - started).total_seconds() / 60
        if mins < 0:
            continue
        buckets.setdefault(sc.id, {"scenario": sc, "points": []})
        buckets[sc.id]["points"].append({"user": u, "min": round(mins)})
    for sid, bk in buckets.items():
        pts = bk["points"]
        avg = round(sum(p["min"] for p in pts) / len(pts))
        scenario_times.append({"scenario": bk["scenario"], "points": pts,
                               "avg_min": avg, "count": len(pts)})
    scenario_times.sort(key=lambda x: x["avg_min"], reverse=True)
    max_scn_min = max((p["min"] for row in scenario_times for p in row["points"]), default=0)
    progress = []
    for u in users:
        attempts = ScenarioAttempt.query.filter_by(user_id=u.id).all()
        completed = [a for a in attempts if a.status == ScenarioAttempt.COMPLETED]
        scores = [a.score for a in attempts if a.score is not None]
        rejects = (ApprovalHistory.query.join(Document)
                   .filter(Document.drafter_id == u.employee_id,
                           ApprovalHistory.action.in_(["REJECT", "DISAGREE"])).count()) if u.employee_id else 0
        errors = ValidationLog.query.filter_by(user_id=u.id, level="ERROR").count()
        progress.append({
            "user": u, "completed": len(completed), "total": len(scenarios),
            "rate": round(len(completed) / len(scenarios) * 100) if scenarios else 0,
            "avg": round(sum(scores) / len(scores)) if scores else None,
            "rejects": rejects, "errors": errors,
        })
    max_err = max((c for _, _, c in top_errors), default=0)
    return render_template("admin/dashboard.html", cards=cards, top_errors=top_errors, max_err=max_err,
                           progress=progress, scenario_times=scenario_times,
                           max_scn_min=max_scn_min)


# ---------------------------------------------------------------- 전체 문서함
@bp.route("/documents")
@admin_required
def documents():
    q = apply_filters(Document.query, request.args)
    page = (q.order_by(func.coalesce(Document.submitted_at, Document.created_at).desc())
            .paginate(page=request.args.get("page", 1, type=int),
                      per_page=current_app.config["PER_PAGE"], error_out=False))
    return render_template("boxes/list.html", box="all", box_title="전체 문서함", page=page, unread=set(),
                           forms=FormTemplate.query.all(), statuses=Document.STATUS_LABELS,
                           args=request.args, endpoint="admin.documents")


# ---------------------------------------------------------------- 관리자 검토 대기함
@bp.route("/review")
@admin_required
def review_queue():
    page = (Document.query.filter(Document.status == Document.ADMIN_REVIEW)
            .order_by(Document.completed_at.desc().nullslast(), Document.submitted_at.desc())
            .paginate(page=request.args.get("page", 1, type=int),
                      per_page=current_app.config["PER_PAGE"], error_out=False))
    return render_template("admin/review_queue.html", page=page)


@bp.route("/review/<int:doc_id>", methods=["POST"])
@admin_required
def review_action(doc_id):
    doc = db.session.get(Document, doc_id) or abort(404)
    actor = current_user.employee
    if actor is None:
        abort(403)
    op = request.form.get("op")
    comment = (request.form.get("comment") or "").strip()
    try:
        if op == "approve":
            apv.admin_approve(doc, actor, comment or None)
            audit(f"REVIEW_APPROVE doc={doc.id}")
            flash("관리자 승인 처리되었습니다.", "success")
        elif op == "reject":
            apv.admin_reject(doc, actor, comment)
            audit(f"REVIEW_REJECT doc={doc.id}")
            flash("관리자 반려 처리되었습니다.", "warning")
        else:
            abort(400)
        db.session.commit()
    except apv.ApprovalError as e:
        db.session.rollback()
        flash(str(e), "danger")
    return redirect(request.form.get("next") or url_for("admin.review_queue"))


# ---------------------------------------------------------------- 결재 이력 / 통계
@bp.route("/histories")
@admin_required
def histories():
    q = ApprovalHistory.query.join(Document)
    user_id = request.args.get("user_id", type=int)
    sel_user = db.session.get(User, user_id) if user_id else None
    if sel_user and sel_user.employee_id:
        q = q.filter(db.or_(ApprovalHistory.actor_id == sel_user.employee_id,
                            Document.drafter_id == sel_user.employee_id))
    if request.args.get("action"):
        q = q.filter(ApprovalHistory.action == request.args["action"])
    if request.args.get("date_from"):
        try:
            q = q.filter(ApprovalHistory.created_at >= datetime.strptime(request.args["date_from"], "%Y-%m-%d"))
        except ValueError:
            pass
    if request.args.get("date_to"):
        try:
            q = q.filter(ApprovalHistory.created_at <
                         datetime.strptime(request.args["date_to"], "%Y-%m-%d") + timedelta(days=1))
        except ValueError:
            pass
    page = q.order_by(ApprovalHistory.created_at.desc()).paginate(
        page=request.args.get("page", 1, type=int), per_page=30, error_out=False)

    stats = []
    for u in User.query.filter(User.role == User.ROLE_TRAINEE).order_by(User.username).all():
        if not u.employee_id:
            continue
        docs = Document.query.filter(Document.drafter_id == u.employee_id, Document.status != Document.DRAFT)
        submitted = docs.count()
        rejected = (ApprovalHistory.query.join(Document)
                    .filter(Document.drafter_id == u.employee_id,
                            ApprovalHistory.action.in_(["REJECT", "DISAGREE"])).count())
        acted = (ApprovalLine.query.filter(ApprovalLine.approver_id == u.employee_id,
                                           ApprovalLine.acted_at.isnot(None),
                                           ApprovalLine.pending_since.isnot(None)).all())
        avg_hours = (sum((l.acted_at - l.pending_since).total_seconds() for l in acted) / len(acted) / 3600
                     if acted else None)
        stats.append({"user": u, "submitted": submitted, "rejected": rejected,
                      "reject_rate": round(rejected / submitted * 100) if submitted else 0,
                      "approved_count": len(acted),
                      "avg_hours": round(avg_hours, 1) if avg_hours is not None else None})
    audits = AdminAuditLog.query.order_by(AdminAuditLog.created_at.desc()).limit(30).all()
    return render_template("admin/histories.html", page=page, stats=stats, users=User.query.all(),
                           sel_user=sel_user, actions=ApprovalHistory.ACTION_LABELS, args=request.args,
                           audits=audits)


# ---------------------------------------------------------------- 조직도
@bp.route("/org", methods=["GET", "POST"])
@admin_required
def org():
    if request.method == "POST":
        op = request.form.get("op")
        try:
            if op == "add_dept":
                parent_id = parse_int(request.form.get("parent_id"))
                parent = db.session.get(Department, parent_id) if parent_id else None
                dept = Department(company_id=1, parent_id=parent.id if parent else None,
                                  name=request.form["name"].strip(), code=request.form["code"].strip().upper(),
                                  sort_order=parse_int(request.form.get("sort_order")) or 0)
                db.session.add(dept)
                audit(f"부서 추가: {dept.name}({dept.code})")
            elif op == "edit_dept":
                dept = db.session.get(Department, parse_int(request.form["id"]))
                dept.name = request.form["name"].strip()
                dept.code = request.form["code"].strip().upper()
                new_parent = parse_int(request.form.get("parent_id"))
                if new_parent != dept.id:
                    dept.parent_id = new_parent
                dept.sort_order = parse_int(request.form.get("sort_order")) or 0
                audit(f"부서 수정: {dept.name}")
            elif op == "delete_dept":
                dept = db.session.get(Department, parse_int(request.form["id"]))
                if dept.employees or dept.children:
                    raise ValueError("소속 사원 또는 하위 부서가 있는 부서는 삭제할 수 없습니다.")
                audit(f"부서 삭제: {dept.name}")
                db.session.delete(dept)
            elif op in ("add_emp", "edit_emp"):
                emp = Employee() if op == "add_emp" else db.session.get(Employee, parse_int(request.form["id"]))
                emp.name = request.form["name"].strip()
                emp.department_id = parse_int(request.form["department_id"])
                emp.position_id = parse_int(request.form["position_id"])
                emp.duty_id = parse_int(request.form["duty_id"])
                emp.bot_rule = json.dumps({"mode": request.form.get("bot_mode", "lenient")})
                if op == "add_emp":
                    db.session.add(emp)
                audit(f"사원 {'추가' if op == 'add_emp' else '수정'}: {emp.name}")
            elif op == "delete_emp":
                emp = db.session.get(Employee, parse_int(request.form["id"]))
                used = (Document.query.filter_by(drafter_id=emp.id).count()
                        + ApprovalLine.query.filter_by(approver_id=emp.id).count())
                if emp.user or used:
                    raise ValueError("계정이 연결되었거나 결재 이력이 있는 사원은 삭제할 수 없습니다.")
                audit(f"사원 삭제: {emp.name}")
                db.session.delete(emp)
            db.session.commit()
            flash("저장되었습니다.", "success")
        except (ValueError, KeyError) as e:
            db.session.rollback()
            flash(str(e) or "입력값을 확인하세요.", "danger")
        except Exception:  # 코드 중복 등 무결성 오류
            db.session.rollback()
            flash("저장에 실패했습니다. 부서코드 중복 등 입력값을 확인하세요.", "danger")
        return redirect(url_for("admin.org", dept=request.form.get("return_dept") or ""))

    roots = Department.query.filter_by(parent_id=None).order_by(Department.sort_order).all()
    sel = db.session.get(Department, request.args.get("dept", type=int) or 0)
    return render_template("admin/org.html", roots=roots, sel=sel,
                           departments=Department.query.order_by(Department.id).all(),
                           positions=Position.query.order_by(Position.rank).all(),
                           duties=Duty.query.order_by(Duty.level).all())


@bp.route("/positions", methods=["GET", "POST"])
@admin_required
def positions():
    if request.method == "POST":
        op = request.form.get("op")
        if op == "position":
            pid = parse_int(request.form.get("id"))
            p = db.session.get(Position, pid) if pid else Position()
            p.name = request.form["name"].strip()
            p.rank = parse_int(request.form["rank"]) or 1
            if not pid:
                db.session.add(p)
            audit(f"직급 저장: {p.name}({p.rank})")
        elif op == "duty":
            did = parse_int(request.form.get("id"))
            d = db.session.get(Duty, did) if did else Duty()
            d.name = request.form["name"].strip()
            d.level = parse_int(request.form["level"]) or 1
            if not did:
                db.session.add(d)
            audit(f"직책 저장: {d.name}({d.level})")
        db.session.commit()
        flash("저장되었습니다.", "success")
        return redirect(url_for("admin.positions"))
    return render_template("admin/positions.html",
                           positions=Position.query.order_by(Position.rank).all(),
                           duties=Duty.query.order_by(Duty.level).all())


@bp.route("/authorities", methods=["GET", "POST"])
@admin_required
def authorities():
    if request.method == "POST":
        op = request.form.get("op")
        if op == "add":
            a = ApprovalAuthority(
                form_template_id=parse_int(request.form["form_template_id"]),
                min_amount=parse_int(request.form.get("min_amount")) or 0,
                max_amount=parse_int(request.form.get("max_amount")),
                final_duty_id=parse_int(request.form["final_duty_id"]),
                agreement_department_id=parse_int(request.form.get("agreement_department_id")),
            )
            db.session.add(a)
            audit("결재권한 추가")
        elif op == "delete":
            a = db.session.get(ApprovalAuthority, parse_int(request.form["id"]))
            if a:
                db.session.delete(a)
                audit("결재권한 삭제")
        db.session.commit()
        flash("저장되었습니다.", "success")
        return redirect(url_for("admin.authorities"))
    rows = (ApprovalAuthority.query.join(FormTemplate)
            .order_by(FormTemplate.id, ApprovalAuthority.min_amount).all())
    return render_template("admin/authorities.html", rows=rows,
                           forms=FormTemplate.query.all(), duties=Duty.query.order_by(Duty.level).all(),
                           departments=Department.query.order_by(Department.id).all())


# ---------------------------------------------------------------- 양식 / 계정과목 / 검증규칙
@bp.route("/forms")
@admin_required
def forms():
    return render_template("admin/forms.html", forms=FormTemplate.query.order_by(FormTemplate.id).all())


@bp.route("/forms/<int:fid>", methods=["GET", "POST"])
@admin_required
def form_edit(fid):
    f = db.session.get(FormTemplate, fid) or abort(404)
    if request.method == "POST":
        try:
            schema = json.loads(request.form["form_schema"])
            if not isinstance(schema.get("fields"), list):
                raise ValueError
        except (ValueError, KeyError):
            flash("양식 스키마 JSON 형식이 올바르지 않습니다. (fields 배열 필요)", "danger")
            return render_template("admin/form_edit.html", f=f, schema_text=request.form.get("form_schema"))
        f.name = request.form["name"].strip()
        f.description = request.form.get("description", "").strip()
        f.requires_attachment = bool(request.form.get("requires_attachment"))
        f.is_active = bool(request.form.get("is_active"))
        f.form_schema = json.dumps(schema, ensure_ascii=False)
        audit(f"양식 수정: {f.name}")
        db.session.commit()
        flash("양식이 저장되었습니다.", "success")
        return redirect(url_for("admin.forms"))
    return render_template("admin/form_edit.html", f=f,
                           schema_text=json.dumps(f.schema, ensure_ascii=False, indent=2))


@bp.route("/accounts", methods=["GET", "POST"])
@admin_required
def accounts():
    if request.method == "POST":
        op = request.form.get("op")
        try:
            if op == "save":
                aid = parse_int(request.form.get("id"))
                a = db.session.get(AccountCode, aid) if aid else AccountCode()
                a.code = request.form["code"].strip()
                a.name = request.form["name"].strip()
                a.keywords = request.form.get("keywords", "").strip()
                if not aid:
                    db.session.add(a)
                audit(f"계정과목 저장: {a.code} {a.name}")
            elif op == "delete":
                a = db.session.get(AccountCode, parse_int(request.form["id"]))
                if a:
                    audit(f"계정과목 삭제: {a.code} {a.name}")
                    db.session.delete(a)
            db.session.commit()
            flash("저장되었습니다.", "success")
        except Exception:
            db.session.rollback()
            flash("저장에 실패했습니다. 코드 중복 여부를 확인하세요.", "danger")
        return redirect(url_for("admin.accounts"))
    return render_template("admin/accounts.html", accounts=AccountCode.query.order_by(AccountCode.code).all())


@bp.route("/rules", methods=["GET", "POST"])
@admin_required
def rules():
    if request.method == "POST":
        r = db.session.get(ValidationRule, parse_int(request.form["id"])) or abort(404)
        r.level = request.form.get("level", r.level)
        r.message = request.form.get("message", r.message).strip() or r.message
        r.is_active = bool(request.form.get("is_active"))
        audit(f"검증규칙 수정: {r.code}")
        db.session.commit()
        flash(f"{r.code} 규칙을 저장했습니다.", "success")
        return redirect(url_for("admin.rules"))
    counts = dict(db.session.query(ValidationLog.rule_code, func.count(ValidationLog.id))
                  .group_by(ValidationLog.rule_code).all())
    return render_template("admin/rules.html", rules=ValidationRule.query.order_by(ValidationRule.code).all(),
                           counts=counts)


# ---------------------------------------------------------------- 시나리오
@bp.route("/scenarios")
@admin_required
def scenarios():
    items = Scenario.query.order_by(Scenario.sort_order).all()
    users = trainees()
    attempts = {(a.user_id, a.scenario_id): a for a in ScenarioAttempt.query.all()}
    return render_template("admin/scenarios.html", items=items, users=users, attempts=attempts)


@bp.route("/scenarios/new", methods=["GET", "POST"])
@bp.route("/scenarios/<int:sid>/edit", methods=["GET", "POST"])
@admin_required
def scenario_edit(sid=None):
    s = db.session.get(Scenario, sid) if sid else Scenario(answer_criteria="{}", sort_order=Scenario.query.count() + 1)
    if sid and s is None:
        abort(404)
    if request.method == "POST":
        try:
            criteria = json.loads(request.form.get("answer_criteria") or "{}")
            if not isinstance(criteria, dict):
                raise ValueError
        except ValueError:
            flash("정답 조건 JSON 형식이 올바르지 않습니다.", "danger")
            return render_template("admin/scenario_edit.html", s=s, forms=FormTemplate.query.all(),
                                   criteria_text=request.form.get("answer_criteria"))
        s.title = request.form["title"].strip()
        s.difficulty = request.form.get("difficulty", "초급")
        s.description = request.form["description"].strip()
        s.learning_points = request.form.get("learning_points", "").strip()
        s.form_template_id = parse_int(request.form["form_template_id"])
        s.time_limit_min = parse_int(request.form.get("time_limit_min")) or 30
        s.sort_order = parse_int(request.form.get("sort_order")) or 0
        s.is_active = bool(request.form.get("is_active"))
        s.answer_criteria = json.dumps(criteria, ensure_ascii=False)
        if not sid:
            db.session.add(s)
        audit(f"시나리오 저장: {s.title}")
        db.session.commit()
        flash("시나리오가 저장되었습니다.", "success")
        return redirect(url_for("admin.scenarios"))
    return render_template("admin/scenario_edit.html", s=s, forms=FormTemplate.query.all(),
                           criteria_text=json.dumps(s.criteria, ensure_ascii=False, indent=2))


# ---------------------------------------------------------------- 사이클 (CYC-01)
@bp.route("/cycles")
@admin_required
def cycles():
    items = Cycle.query.order_by(Cycle.created_at.desc()).all()
    return render_template("admin/cycles.html", cycles=items,
                           templates=CycleTemplate.query.order_by(CycleTemplate.name).all())


@bp.route("/cycles/new", methods=["GET", "POST"])
@admin_required
def cycle_new():
    tpl_code = request.args.get("template") or request.form.get("template_code")
    tpl = CycleTemplate.query.filter_by(code=tpl_code).first() if tpl_code else None

    if request.method == "POST" and tpl:
        try:
            cycle = Cycle(name=request.form["name"].strip(),
                          description=request.form.get("description", "").strip(),
                          template_code=tpl.code, is_active=bool(request.form.get("is_active", "on")))
            db.session.add(cycle)
            db.session.flush()

            form_cache = {f.code: f for f in FormTemplate.query.all()}
            base_sort = (db.session.query(func.max(Scenario.sort_order)).scalar() or 0)
            for idx, step in enumerate(tpl.steps, start=1):
                form = form_cache.get(request.form.get(f"form_{idx}") or step.get("form_code"))
                if not form:
                    continue
                s = Scenario(
                    title=request.form.get(f"title_{idx}", "").strip() or step.get("title", ""),
                    difficulty=request.form.get(f"difficulty_{idx}") or step.get("difficulty", "초급"),
                    description=request.form.get(f"description_{idx}", "").strip()
                               or step.get("description_template", ""),
                    form_template_id=form.id,
                    learning_points=request.form.get(f"learning_{idx}", "").strip()
                                     or step.get("learning_points", ""),
                    answer_criteria=json.dumps(step.get("criteria", {}), ensure_ascii=False),
                    sort_order=base_sort + idx,
                    cycle_id=cycle.id, cycle_order=step.get("order", idx),
                    is_active=True,
                )
                db.session.add(s)
            audit(f"사이클 등록: {cycle.name} ({tpl.code})")
            db.session.commit()
            flash("사이클을 등록했습니다.", "success")
            return redirect(url_for("admin.cycle_detail", cid=cycle.id))
        except Exception as e:
            db.session.rollback()
            flash(f"저장에 실패했습니다: {e}", "danger")

    return render_template("admin/cycle_new.html", tpl=tpl,
                           templates=CycleTemplate.query.order_by(CycleTemplate.name).all(),
                           forms=FormTemplate.query.filter_by(is_active=True).all())


@bp.route("/cycles/<int:cid>", methods=["GET", "POST"])
@admin_required
def cycle_detail(cid):
    cycle = db.session.get(Cycle, cid) or abort(404)
    if request.method == "POST":
        op = request.form.get("op")
        if op == "toggle":
            cycle.is_active = not cycle.is_active
            audit(f"사이클 {'사용' if cycle.is_active else '중지'}: {cycle.name}")
        elif op == "delete":
            Scenario.query.filter_by(cycle_id=cycle.id).update({"cycle_id": None, "cycle_order": 0})
            audit(f"사이클 삭제: {cycle.name}")
            db.session.delete(cycle)
            db.session.commit()
            flash("사이클을 삭제했습니다.", "success")
            return redirect(url_for("admin.cycles"))
        db.session.commit()
        flash("저장되었습니다.", "success")
        return redirect(url_for("admin.cycle_detail", cid=cid))
    return render_template("admin/cycle_detail.html", cycle=cycle)


# ---------------------------------------------------------------- 계정 관리
@bp.route("/users", methods=["GET", "POST"])
@admin_required
def users():
    if request.method == "POST":
        op = request.form.get("op")
        try:
            if op == "create":
                _create_user(request.form["username"].strip(), request.form["password"],
                             request.form.get("role", User.ROLE_TRAINEE), request.form.get("name", "").strip(),
                             parse_int(request.form.get("department_id")), parse_int(request.form.get("employee_id")))
                flash("계정을 생성했습니다.", "success")
            elif op == "csv":
                f = request.files.get("csv_file")
                if not f:
                    raise ValueError("CSV 파일을 선택하세요.")
                text = f.read().decode("utf-8-sig")
                created = 0
                for row in csv.DictReader(io.StringIO(text)):
                    dept = Department.query.filter_by(code=(row.get("dept_code") or "").strip().upper()).first()
                    if not dept:
                        raise ValueError(f"부서코드를 찾을 수 없습니다: {row.get('dept_code')}")
                    _create_user(row["username"].strip(), row["password"].strip(), User.ROLE_TRAINEE,
                                 row["name"].strip(), dept.id, None)
                    created += 1
                flash(f"{created}개 계정을 생성했습니다.", "success")
            elif op == "reset_pw":
                u = db.session.get(User, parse_int(request.form["id"]))
                new_pw = request.form.get("password") or ""
                if len(new_pw) < 4:
                    raise ValueError("비밀번호는 4자 이상 입력하세요.")
                u.set_password(new_pw)
                audit(f"비밀번호 초기화: {u.username}")
                flash(f"{u.username} 비밀번호를 변경했습니다.", "success")
            elif op == "toggle":
                u = db.session.get(User, parse_int(request.form["id"]))
                if u.id == current_user.id:
                    raise ValueError("본인 계정은 비활성화할 수 없습니다.")
                u.is_active_flag = not u.is_active_flag
                audit(f"계정 {'활성화' if u.is_active_flag else '비활성화'}: {u.username}")
                flash("변경되었습니다.", "success")
            db.session.commit()
        except (ValueError, KeyError) as e:
            db.session.rollback()
            flash(str(e) or "입력값을 확인하세요.", "danger")
        return redirect(url_for("admin.users"))
    free_emps = Employee.query.filter(~Employee.id.in_(
        db.session.query(User.employee_id).filter(User.employee_id.isnot(None)))).all()
    return render_template("admin/users.html", users=User.query.order_by(User.role, User.username).all(),
                           departments=Department.query.order_by(Department.id).all(), free_emps=free_emps)


def _create_user(username, password, role, name, department_id, employee_id):
    if not username or len(password) < 4:
        raise ValueError("아이디와 4자 이상 비밀번호를 입력하세요.")
    if User.query.filter_by(username=username).first():
        raise ValueError(f"이미 존재하는 아이디입니다: {username}")
    emp = db.session.get(Employee, employee_id) if employee_id else None
    if emp is None:
        if not name or not department_id:
            raise ValueError("연결할 사원을 선택하거나, 이름과 부서를 입력하세요.")
        emp = Employee(name=name, department_id=department_id,
                       position_id=Position.query.order_by(Position.rank).first().id,
                       duty_id=Duty.query.order_by(Duty.level).first().id,
                       bot_rule=json.dumps({"mode": "lenient"}))
        db.session.add(emp)
        db.session.flush()
    elif emp.user:
        raise ValueError("이미 계정이 연결된 사원입니다.")
    u = User(username=username, role=role if role in (User.ROLE_ADMIN, User.ROLE_TRAINEE) else User.ROLE_TRAINEE,
             employee_id=emp.id)
    u.set_password(password)
    db.session.add(u)
    audit(f"계정 생성: {username}")


# ---------------------------------------------------------------- 실습 데이터 초기화
@bp.route("/reset", methods=["GET", "POST"])
@admin_required
def reset():
    if request.method == "POST":
        if request.form.get("confirm") != "초기화":
            flash("확인 문구 '초기화'를 정확히 입력하세요.", "danger")
            return redirect(url_for("admin.reset"))
        user_id = parse_int(request.form.get("user_id"))
        if user_id:
            u = db.session.get(User, user_id)
            doc_ids = [d.id for d in Document.query.filter_by(drafter_id=u.employee_id)]
            _delete_docs(doc_ids)
            ScenarioAttempt.query.filter_by(user_id=u.id).delete()
            ValidationLog.query.filter_by(user_id=u.id).delete()
            Notification.query.filter_by(user_id=u.id).delete()
            audit(f"실습 데이터 초기화: {u.username}")
        else:
            _delete_docs([d.id for d in Document.query.all()])
            ScenarioAttempt.query.delete()
            ValidationLog.query.delete()
            Notification.query.delete()
            audit("실습 데이터 전체 초기화")
        db.session.commit()
        flash("실습 데이터를 초기화했습니다. (조직도·양식·시나리오는 유지)", "success")
        return redirect(url_for("admin.dashboard"))
    return render_template("admin/reset.html", users=trainees())


def _delete_docs(doc_ids):
    if not doc_ids:
        return
    # 다른 문서가 참조하는 링크 해제
    Document.query.filter(Document.parent_document_id.in_(doc_ids)).update(
        {"parent_document_id": None}, synchronize_session=False)
    Document.query.filter(Document.ref_document_id.in_(doc_ids)).update(
        {"ref_document_id": None}, synchronize_session=False)
    ApprovalLine.query.filter(ApprovalLine.document_id.in_(doc_ids)).delete(synchronize_session=False)
    ApprovalHistory.query.filter(ApprovalHistory.document_id.in_(doc_ids)).delete(synchronize_session=False)
    Attachment.query.filter(Attachment.document_id.in_(doc_ids)).delete(synchronize_session=False)
    ValidationLog.query.filter(ValidationLog.document_id.in_(doc_ids)).update(
        {"document_id": None}, synchronize_session=False)
    Document.query.filter(Document.id.in_(doc_ids)).delete(synchronize_session=False)


# ================================================================
# QUIZ-01~03: 매뉴얼 이해도 퀴즈 (AI 생성)
# ================================================================
@bp.route("/quizzes")
@admin_required
def quizzes():
    sets = QuizSet.query.order_by(QuizSet.created_at.desc()).all()
    api_configured = bool((current_app.config.get("ANTHROPIC_API_KEY")
                           or __import__("os").environ.get("ANTHROPIC_API_KEY") or "").strip())
    return render_template("admin/quizzes.html", sets=sets, api_configured=api_configured)


@bp.route("/quizzes/new", methods=["GET", "POST"])
@admin_required
def quiz_new():
    """AI에게 문항 생성을 요청한 뒤 미리보기 후 저장한다."""
    if request.method == "POST":
        title = (request.form.get("title") or "").strip() or "매뉴얼 이해도 퀴즈"
        topic = (request.form.get("topic") or "").strip()
        difficulty = request.form.get("difficulty") or "초급"
        count = max(1, min(20, parse_int(request.form.get("count")) or 5))
        action = request.form.get("action")

        if action == "generate":
            # AI 호출 → 미리보기 화면으로
            manual = ai_quiz_service.build_manual_text()
            try:
                result = ai_quiz_service.generate(manual, topic, difficulty, count)
            except Exception as e:  # noqa: BLE001
                flash(f"문항 생성 실패: {e}", "danger")
                return render_template("admin/quiz_new.html",
                                       form={"title": title, "topic": topic,
                                             "difficulty": difficulty, "count": count})
            return render_template("admin/quiz_new.html",
                                   form={"title": title, "topic": topic,
                                         "difficulty": difficulty, "count": count},
                                   preview=result)

        if action == "save":
            # hidden input으로 넘어온 generated JSON을 저장
            payload = request.form.get("generated_json") or ""
            try:
                data = json.loads(payload)
            except json.JSONDecodeError:
                flash("저장할 문항 데이터가 손상되었습니다. 다시 생성하세요.", "danger")
                return redirect(url_for("admin.quiz_new"))
            source = request.form.get("source") or "AI"
            model = request.form.get("model") or ""
            qset = QuizSet(title=title, topic=topic, difficulty=difficulty,
                           source=source, model=model, created_by=current_user.id,
                           is_published=True)
            db.session.add(qset)
            db.session.flush()
            for i, q in enumerate(data.get("questions") or []):
                db.session.add(QuizQuestion(
                    quiz_set_id=qset.id, sort_order=i,
                    question=q.get("question", "").strip(),
                    choices_json=json.dumps(q.get("choices") or [], ensure_ascii=False),
                    correct_index=int(q.get("correct_index") or 0),
                    explanation=(q.get("explanation") or "").strip(),
                ))
            audit(f"퀴즈 생성 [{qset.id}] '{title}' {len(data.get('questions') or [])}문항 (source={source})")
            db.session.commit()
            flash(f"퀴즈 '{title}' 저장 완료 ({qset.question_count}문항)", "success")
            return redirect(url_for("admin.quiz_detail", qid=qset.id))

    return render_template("admin/quiz_new.html")


@bp.route("/quizzes/<int:qid>")
@admin_required
def quiz_detail(qid):
    qset = QuizSet.query.get_or_404(qid)
    attempts = (QuizAttempt.query.filter_by(quiz_set_id=qid, status=QuizAttempt.SUBMITTED)
                .order_by(QuizAttempt.submitted_at.desc()).all())
    return render_template("admin/quiz_detail.html", qset=qset, attempts=attempts)


@bp.route("/quizzes/<int:qid>/toggle", methods=["POST"])
@admin_required
def quiz_toggle(qid):
    qset = QuizSet.query.get_or_404(qid)
    qset.is_published = not qset.is_published
    audit(f"퀴즈 공개 상태 변경 [{qid}] → {'공개' if qset.is_published else '비공개'}")
    db.session.commit()
    flash(f"'{qset.title}' {'공개' if qset.is_published else '비공개'} 처리했습니다.", "info")
    return redirect(url_for("admin.quiz_detail", qid=qid))


@bp.route("/quizzes/<int:qid>/delete", methods=["POST"])
@admin_required
def quiz_delete(qid):
    qset = QuizSet.query.get_or_404(qid)
    title = qset.title
    db.session.delete(qset)
    audit(f"퀴즈 삭제 [{qid}] '{title}'")
    db.session.commit()
    flash(f"'{title}' 퀴즈를 삭제했습니다.", "info")
    return redirect(url_for("admin.quizzes"))


# ---------------------------------------------------------------- 온보딩 콘텐츠 관리 (회사 매뉴얼·인수인계서·인사 매뉴얼)
def _onb_doc(slug):
    return OnbDoc.query.filter_by(slug=slug).first_or_404()


def _renumber(doc):
    for i, s in enumerate(sorted(doc.sections, key=lambda x: (x.sort_order or 0, x.id)), start=1):
        s.sort_order = i


@bp.route("/onboarding")
@admin_required
def onb_list():
    docs = OnbDoc.query.order_by(OnbDoc.sort_order, OnbDoc.id).all()
    return render_template("admin/onb_list.html", docs=docs)


@bp.route("/onboarding/create", methods=["POST"])
@admin_required
def onb_create():
    from seeds.onboarding_content import create_blank_doc, create_hr_template
    if request.form.get("op") == "hr":
        doc = create_hr_template()
    else:
        title = (request.form.get("title") or "").strip()[:100]
        if not title:
            flash("문서 제목을 입력하세요.", "warning")
            return redirect(url_for("admin.onb_list"))
        doc = create_blank_doc(title)
    audit(f"온보딩 문서 생성: {doc.title}")
    db.session.commit()
    flash(f"'{doc.title}' 문서를 만들었습니다. 내용을 채운 뒤 공개로 바꾸면 교육자에게 보입니다.", "success")
    return redirect(url_for("admin.onb_doc", slug=doc.slug))


@bp.route("/onboarding/<slug>")
@admin_required
def onb_doc(slug):
    from .onboarding import doc_context
    return render_template("admin/onb_doc.html", doc=_onb_doc(slug), **doc_context())


@bp.route("/onboarding/<slug>/meta", methods=["POST"])
@admin_required
def onb_meta(slug):
    doc = _onb_doc(slug)
    title = (request.form.get("title") or "").strip()[:100]
    if not title:
        flash("제목을 입력하세요.", "warning")
        return redirect(url_for("admin.onb_doc", slug=slug))
    doc.title = title
    doc.description = (request.form.get("description") or "").strip()[:300]
    doc.is_published = bool(request.form.get("is_published"))
    audit(f"온보딩 문서 정보 수정: {doc.title} ({'공개' if doc.is_published else '비공개'})")
    db.session.commit()
    flash("저장되었습니다.", "success")
    return redirect(url_for("admin.onb_doc", slug=slug))


@bp.route("/onboarding/<slug>/delete", methods=["POST"])
@admin_required
def onb_delete(slug):
    doc = _onb_doc(slug)
    if doc.is_system:
        flash("회사 매뉴얼과 인수인계서는 삭제할 수 없습니다.", "warning")
        return redirect(url_for("admin.onb_doc", slug=slug))
    audit(f"온보딩 문서 삭제: {doc.title}")
    db.session.delete(doc)
    db.session.commit()
    flash("문서를 삭제했습니다.", "success")
    return redirect(url_for("admin.onb_list"))


@bp.route("/onboarding/<slug>/sections/<int:sid>", methods=["GET", "POST"])
@admin_required
def onb_section_edit(slug, sid):
    """sid=0 이면 새 섹션."""
    doc = _onb_doc(slug)
    sec = None
    if sid:
        sec = db.session.get(OnbSection, sid)
        if sec is None or sec.doc_id != doc.id:
            abort(404)
    if request.method == "POST":
        title = (request.form.get("title") or "").strip()[:150]
        if not title:
            flash("섹션 제목을 입력하세요.", "warning")
            return redirect(url_for("admin.onb_section_edit", slug=slug, sid=sid))
        block = request.form.get("block", "")
        if block not in ("", "org", "authority"):
            block = ""
        if sec is None:
            sec = OnbSection(doc=doc, sort_order=len(doc.sections) + 1)
            db.session.add(sec)
        sec.title = title
        sec.body = (request.form.get("body") or "")[:50000]
        sec.block = block
        doc.updated_at = datetime.now()
        audit(f"온보딩 섹션 저장: {doc.title} > {sec.title}")
        db.session.commit()
        flash("저장되었습니다.", "success")
        return redirect(url_for("admin.onb_doc", slug=slug) + f"#sec-{sec.id}")
    return render_template("admin/onb_section_edit.html", doc=doc, sec=sec)


@bp.route("/onboarding/<slug>/sections/<int:sid>/delete", methods=["POST"])
@admin_required
def onb_section_delete(slug, sid):
    doc = _onb_doc(slug)
    sec = db.session.get(OnbSection, sid)
    if sec is None or sec.doc_id != doc.id:
        abort(404)
    audit(f"온보딩 섹션 삭제: {doc.title} > {sec.title}")
    db.session.delete(sec)
    db.session.flush()
    db.session.refresh(doc)
    _renumber(doc)
    db.session.commit()
    flash("섹션을 삭제했습니다.", "success")
    return redirect(url_for("admin.onb_doc", slug=slug))


@bp.route("/onboarding/<slug>/sections/<int:sid>/move", methods=["POST"])
@admin_required
def onb_section_move(slug, sid):
    doc = _onb_doc(slug)
    _renumber(doc)
    ordered = sorted(doc.sections, key=lambda x: x.sort_order)
    idx = next((i for i, s in enumerate(ordered) if s.id == sid), None)
    if idx is None:
        abort(404)
    j = idx - 1 if request.form.get("dir") == "up" else idx + 1
    if 0 <= j < len(ordered):
        ordered[idx].sort_order, ordered[j].sort_order = ordered[j].sort_order, ordered[idx].sort_order
        audit(f"온보딩 섹션 순서 변경: {doc.title} > {ordered[idx].title}")
    db.session.commit()
    return redirect(url_for("admin.onb_doc", slug=slug) + f"#sec-{sid}")
