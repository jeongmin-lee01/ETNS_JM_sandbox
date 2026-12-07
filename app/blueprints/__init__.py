from functools import wraps

from flask import abort
from flask_login import current_user, login_required


def admin_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if not current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def trainee_required(view):
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.is_admin:
            abort(403)
        return view(*args, **kwargs)
    return wrapper


def employee_required(view):
    """조직도 사원과 연결된 계정만 (문서 작성/결재)."""
    @wraps(view)
    @login_required
    def wrapper(*args, **kwargs):
        if current_user.employee is None:
            abort(403)
        return view(*args, **kwargs)
    return wrapper
