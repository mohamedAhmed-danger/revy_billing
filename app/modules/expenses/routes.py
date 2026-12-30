from datetime import date
from uuid import uuid4

from flask import Blueprint, flash, redirect, render_template, request, url_for
from flask_login import current_user

from app.core.permissions import roles_required
from app.extensions import db
from app.modules.ledger.settlement import pay
from app.modules.treasury.service import TreasuryService
from app.modules.users.enums import UserRole
from app.modules.projects.models import Project
from app.modules.projects.service import link_expense
from .models import Expense, ExpenseCategory
from .service import add_category, record_expense

expenses_bp = Blueprint("expenses", __name__, url_prefix="/expenses")


@expenses_bp.get("/")
@roles_required(UserRole.ADMIN, UserRole.ACCOUNTANT)
def index():
    return render_template(
        "expenses/index.html", today=date.today(), uuid4=uuid4,
        accounts=TreasuryService.get_accounts(),
        projects=db.session.scalars(db.select(Project)).all(),
        categories=db.session.scalars(db.select(ExpenseCategory).order_by(ExpenseCategory.name)).all(),
        expenses=db.session.scalars(db.select(Expense).order_by(Expense.id.desc())).all(),
    )


def submit(operation, *args, **kwargs):
    try:
        operation(*args, current_user.id, **kwargs)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Saved successfully.", "success")
    return redirect(url_for("expenses.index"))


@expenses_bp.post("/categories")
@roles_required(UserRole.ACCOUNTANT)
def category():
    return submit(add_category, request.form.get("name", ""))


@expenses_bp.post("/")
@roles_required(UserRole.ACCOUNTANT)
def create():
    form = request.form
    return submit(record_expense, form.get("category_id", type=int),
                  form.get("reference", ""), form.get("description", ""),
                  "", form.get("incurred_on", ""), form.get("amount", ""), project_id=form.get("project_id", ""))


@expenses_bp.post("/<int:expense_id>/link")
@roles_required(UserRole.ACCOUNTANT)
def reconcile(expense_id):
    try:
        link_expense(current_user, expense_id, request.form)
    except ValueError as error:
        flash(str(error), "error")
    return redirect(url_for("expenses.index"))


@expenses_bp.post("/<int:expense_id>/pay")
@roles_required(UserRole.ACCOUNTANT)
def payment(expense_id):
    return submit(pay, Expense, expense_id, request.form.get("account_id", type=int),
                  request.form.get("amount", ""), request.form.get("request_reference", ""))
