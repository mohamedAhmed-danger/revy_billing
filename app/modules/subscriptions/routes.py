from uuid import uuid4

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.core.permissions import roles_required
from app.extensions import db
from app.modules.projects.models import Project
from app.modules.users.enums import UserRole as Role
from app.modules.treasury.service import TreasuryService
from . import billing, installed, monitor
from .models import Subscription

subscriptions_bp = Blueprint("subscriptions", __name__, url_prefix="/subscriptions")
finance = roles_required(Role.ADMIN, Role.ACCOUNTANT)
admin = roles_required(Role.ADMIN)


@subscriptions_bp.before_request
def check_schema():
    if not installed():
        flash("Subscriptions require database revision ca8c6fc55d31.", "error")
        return redirect(url_for("projects.index"))


@subscriptions_bp.get("/monitor/<int:project_id>")
@finance
def monitoring(project_id):
    project = db.get_or_404(Project, project_id)
    return render_template("subscriptions/monitor.html", project=project,
                           confirmed=monitor.latest(project),
                           rows=db.session.scalars(monitor.history(project_id)))


@subscriptions_bp.post("/monitor/<int:project_id>/refresh")
@admin
def refresh(project_id):
    try:
        ok = monitor.sync(project_id, current_user.id)
        flash("Monitoring refreshed." if ok else "Refresh failed. See history.")
    except ValueError as error:
        flash(str(error))
    return redirect(url_for("subscriptions.monitoring", project_id=project_id))


@subscriptions_bp.get("/")
@finance
def index():
    services = []
    for project in db.session.scalars(db.select(Project).order_by(Project.id)):
        if project.current.endpoint:
            services.append((project, monitor.latest(project),
                             db.session.scalar(monitor.history(project.id).limit(1))))
    return render_template("subscriptions/index.html", services=services,
                           subscriptions=db.session.scalars(db.select(Subscription)))


@subscriptions_bp.get("/<int:key>")
@finance
def detail(key):
    sub = db.get_or_404(Subscription, key)
    return render_template("subscriptions/detail.html", sub=sub, token=uuid4().hex,
                           accounts=TreasuryService.get_accounts(),
                           collectible=billing.collectible(sub))


@subscriptions_bp.post("/<int:key>/payments")
@roles_required(Role.ACCOUNTANT)
def payment(key):
    try:
        billing.pay(current_user, key, request.form)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Subscription payment posted.", "success")
    return redirect(url_for("subscriptions.detail", key=key))
