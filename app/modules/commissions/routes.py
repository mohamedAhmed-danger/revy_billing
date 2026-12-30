from datetime import date
from uuid import uuid4

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.core.permissions import roles_required
from app.modules.treasury.service import TreasuryService
from app.modules.users.enums import UserRole as Role
from . import installed, service
from .report import monthly

commissions_bp = Blueprint("commissions", __name__, url_prefix="/commissions")


@commissions_bp.get("/")
@roles_required(Role.ADMIN, Role.ACCOUNTANT, Role.SALES)
def index():
    if not installed():
        flash("Commission reporting requires the Batch 4 migration.", "error")
        return redirect(url_for("projects.index"))
    employee_id = None
    if current_user.role == Role.SALES:
        employee = current_user.employee
        if not employee or not employee.is_active:
            abort(403)
        employee_id = employee.id
    rows = monthly(employee_id)
    month = request.args.get("month", "")
    if month:
        try:
            selected = date.fromisoformat(month + "-01")
        except ValueError:
            abort(400)
    else:
        selected = None
    visible = [r for r in rows.values() if selected is None or r.month == selected]
    visible.sort(key=lambda r: (r.month, r.employee.id), reverse=True)
    accounts = TreasuryService.get_accounts() if current_user.role == Role.ACCOUNTANT else []
    return render_template("commissions/index.html", rows=visible, month=month,
                           accounts=accounts, uuid4=uuid4, offers=service.offers(rows))


def submit(operation, key):
    if not installed():
        abort(409)
    try:
        operation(current_user, key, request.form)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Commission updated.", "success")
    return redirect(url_for("commissions.index"))


@commissions_bp.post("/<int:employee_id>/approve")
@roles_required(Role.ADMIN)
def approve(employee_id):
    return submit(service.approve, employee_id)


@commissions_bp.post("/approvals/<int:approval_id>/pay")
@roles_required(Role.ACCOUNTANT)
def pay(approval_id):
    return submit(service.standalone, approval_id)
