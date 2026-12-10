from datetime import datetime


def won(value):
    if value is None or value == "":
        return ""
    try:
        return f"{int(value):,}"
    except (TypeError, ValueError):
        return value


def dt(value, fmt="%Y-%m-%d %H:%M"):
    if not value:
        return ""
    if isinstance(value, datetime):
        return value.strftime(fmt)
    return value


STATUS_BADGES = {
    "DRAFT": "secondary", "IN_PROGRESS": "primary", "ADMIN_REVIEW": "warning",
    "APPROVED": "success", "REJECTED": "danger", "WITHDRAWN": "warning",
    "WAITING": "light", "PENDING": "primary", "SKIPPED": "secondary", "REF": "info",
}


def status_badge(value):
    return STATUS_BADGES.get(value, "secondary")


def register_filters(app):
    app.jinja_env.filters["won"] = won
    app.jinja_env.filters["dt"] = dt
    app.jinja_env.filters["status_badge"] = status_badge
    from .onb_render import onb_body
    app.jinja_env.filters["onb_body"] = onb_body
