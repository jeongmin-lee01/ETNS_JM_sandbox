from flask import Blueprint, jsonify, redirect, render_template, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import Department, Notification, Scenario, ScenarioAttempt
from ..services import notification_service as noti
from ..services.box_service import box_query

bp = Blueprint("main", __name__)


@bp.route("/")
@login_required
def home():
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    emp = current_user.employee
    pending = box_query("pending", emp).order_by(db.desc("submitted_at")).limit(5).all() if emp else []
    progress = box_query("progress", emp).order_by(db.desc("submitted_at")).limit(5).all() if emp else []
    notifications = (Notification.query.filter_by(user_id=current_user.id)
                     .order_by(Notification.created_at.desc()).limit(6).all())
    attempts = {a.scenario_id: a for a in ScenarioAttempt.query.filter_by(user_id=current_user.id)}
    scenarios = Scenario.query.filter_by(is_active=True).order_by(Scenario.sort_order).all()
    done = sum(1 for a in attempts.values() if a.status == ScenarioAttempt.COMPLETED)
    return render_template("main/home.html", pending=pending, progress=progress,
                           notifications=notifications, scenarios=scenarios, attempts=attempts, done=done)


@bp.route("/org")
@login_required
def org_chart():
    roots = Department.query.filter_by(parent_id=None).order_by(Department.sort_order).all()
    return render_template("main/org.html", roots=roots)


@bp.route("/notifications")
@login_required
def notifications():
    items = (Notification.query.filter_by(user_id=current_user.id)
             .order_by(Notification.created_at.desc()).limit(200).all())
    return render_template("main/notifications.html", items=items)


@bp.route("/notifications/<int:nid>/go")
@login_required
def notification_go(nid):
    n = Notification.query.filter_by(id=nid, user_id=current_user.id).first_or_404()
    n.is_read = True
    db.session.commit()
    return redirect(n.link_url or url_for("main.notifications"))


# ---------------------------------------------------------------- API
@bp.route("/api/notifications")
@login_required
def api_notifications():
    items = (Notification.query.filter_by(user_id=current_user.id)
             .order_by(Notification.created_at.desc()).limit(10).all())
    return jsonify([{
        "id": n.id, "message": n.message, "is_read": n.is_read, "type": n.type,
        "created_at": n.created_at.strftime("%m-%d %H:%M"),
        "url": url_for("main.notification_go", nid=n.id),
    } for n in items])


@bp.route("/api/notifications/unread-count")
@login_required
def api_unread_count():
    if current_user.is_admin:
        noti.check_delays()
    count = Notification.query.filter_by(user_id=current_user.id, is_read=False).count()
    return jsonify({"count": count})


@bp.route("/api/notifications/<int:nid>/read", methods=["POST"])
@login_required
def api_read(nid):
    n = Notification.query.filter_by(id=nid, user_id=current_user.id).first_or_404()
    n.is_read = True
    db.session.commit()
    return jsonify({"ok": True})


@bp.route("/api/notifications/read-all", methods=["POST"])
@login_required
def api_read_all():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update({"is_read": True})
    db.session.commit()
    return jsonify({"ok": True})


@bp.route("/api/org/tree")
@login_required
def api_org_tree():
    def node(d):
        return {
            "id": d.id, "name": d.name, "code": d.code,
            "employees": [{"id": e.id, "name": e.name, "position": e.position.name, "duty": e.duty.name,
                           "rank": e.position.rank, "is_virtual": e.is_virtual}
                          for e in sorted(d.employees, key=lambda e: (-e.duty.level, -e.position.rank))],
            "children": [node(c) for c in sorted(d.children, key=lambda c: c.sort_order)],
        }
    roots = Department.query.filter_by(parent_id=None).order_by(Department.sort_order).all()
    return jsonify([node(r) for r in roots])
