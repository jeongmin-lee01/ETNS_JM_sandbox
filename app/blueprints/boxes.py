from flask import Blueprint, abort, current_app, render_template, request

from ..extensions import db
from ..models import Document, FormTemplate
from ..services.box_service import BOXES, apply_filters, box_query, unread_doc_ids
from . import employee_required

bp = Blueprint("boxes", __name__)


@bp.route("/boxes/<box>")
@employee_required
def box(box):
    from flask_login import current_user
    if box not in BOXES:
        abort(404)
    emp = current_user.employee
    q = apply_filters(box_query(box, emp), request.args)
    order = Document.updated_at.desc() if box == "temp" else db.func.coalesce(
        Document.submitted_at, Document.created_at).desc()
    page = q.order_by(order).paginate(page=request.args.get("page", 1, type=int),
                                      per_page=current_app.config["PER_PAGE"], error_out=False)
    unread = unread_doc_ids(emp, [d.id for d in page.items])
    forms = FormTemplate.query.order_by(FormTemplate.id).all()
    return render_template("boxes/list.html", box=box, box_title=BOXES[box], page=page, unread=unread,
                           forms=forms, statuses=Document.STATUS_LABELS, args=request.args,
                           endpoint="boxes.box")
