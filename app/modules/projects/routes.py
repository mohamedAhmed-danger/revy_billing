from io import BytesIO
from uuid import uuid4

from flask import Blueprint, abort, flash, redirect, render_template, request, send_file, url_for
from flask_login import current_user

from app.core.permissions import roles_required
from app.extensions import db
from app.modules.treasury.service import TreasuryService
from app.modules.users.enums import UserRole as Role
from app.modules.ledger.models import FinancialTransaction
from . import service, collections, corrections
from .models import Attachment, Audit, Client, Correction, Project

projects_bp = Blueprint("projects", __name__, url_prefix="/projects")
members = roles_required(Role.SALES, Role.ADMIN, Role.ACCOUNTANT)
finance = roles_required(Role.ADMIN, Role.ACCOUNTANT)


def submit(operation, *args, project_id=None):
    try:
        operation(current_user, *args)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Saved successfully.", "success")
    if project_id:
        return redirect(url_for("projects.detail", project_id=project_id))
    return redirect(url_for("projects.index"))


def clients():
    return db.session.scalars(db.select(Client).order_by(Client.name)).all()


def visible():
    query = db.select(Project)
    if current_user.role == Role.SALES:
        query = query.where(Project.created_by_user_id == current_user.id)
    return query


def get_project(project_id):
    project = db.session.scalar(visible().where(Project.id == project_id))
    if project is None:
        abort(404)
    return project


@projects_bp.get("/")
@members
def index():
    return render_template("projects/index.html", clients=clients(),
                           projects=db.session.scalars(visible().order_by(Project.id.desc())).all())


@projects_bp.post("/clients")
@roles_required(Role.SALES)
def client():
    return submit(service.create_client, request.form)


@projects_bp.post("/")
@roles_required(Role.SALES)
def create():
    return submit(service.create_project, request.form, request.files.getlist("attachments"))


@projects_bp.get("/<int:project_id>")
@members
def detail(project_id):
    project = get_project(project_id)
    accounts = TreasuryService.get_accounts() if current_user.role == Role.ACCOUNTANT else []
    return render_template("projects/detail.html", project=project, clients=clients(),
                           statuses=service.STATUSES, accounts=accounts, token=uuid4().hex)


@projects_bp.get("/<int:project_id>/files/<int:file_id>")
@members
def download(project_id, file_id):
    get_project(project_id)
    file = db.session.get(Attachment, file_id)
    if not file or file.project_id != project_id:
        abort(404)
    response = send_file(BytesIO(file.content), mimetype="application/octet-stream",
                         as_attachment=True, download_name=file.filename)
    response.cache_control.no_store = True
    return response


@projects_bp.post("/<int:project_id>/changes")
@roles_required(Role.SALES)
def change(project_id):
    get_project(project_id)
    return submit(service.request_change, project_id, request.form,
                  request.files.getlist("attachments"), project_id=project_id)


@projects_bp.post("/<int:project_id>/changes/<int:change_id>")
@finance
def review(project_id, change_id):
    return submit(service.review, project_id, change_id, request.form, project_id=project_id)


@projects_bp.post("/<int:project_id>/status")
@roles_required(Role.ADMIN)
def status(project_id):
    return submit(service.set_status, project_id, request.form, project_id=project_id)


@projects_bp.post("/<int:project_id>/collections")
@roles_required(Role.ACCOUNTANT)
def collect(project_id):
    return submit(collections.collect, project_id, request.form, project_id=project_id)


@projects_bp.get("/audit")
@finance
def audit():
    return render_template("projects/audit.html",
                           rows=db.session.scalars(db.select(Audit).where(
                               True if current_user.role == Role.ADMIN else
                               Audit.event.notin_(["User created", "User updated", "Password reset"])
                           ).order_by(Audit.id.desc())))


@projects_bp.get("/corrections")
@finance
def corrections_index():
    transactions = db.session.scalars(db.select(FinancialTransaction).where(
        FinancialTransaction.transaction_type.in_(corrections.TYPES)
    ).order_by(FinancialTransaction.id.desc())).all()
    return render_template("projects/corrections.html", transactions=transactions,
                           requests=db.session.scalars(db.select(Correction).order_by(Correction.id.desc())),
                           accounts=TreasuryService.get_accounts(), source=corrections.source)


def correction_action(operation, key):
    try:
        operation(current_user, key, request.form)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Correction saved.", "success")
    return redirect(url_for("projects.corrections_index"))


@projects_bp.post("/corrections/request/<int:tx_id>")
@roles_required(Role.ACCOUNTANT)
def propose(tx_id):
    return correction_action(corrections.propose, tx_id)


@projects_bp.post("/corrections/review/<int:correction_id>")
@roles_required(Role.ADMIN)
def decide(correction_id):
    return correction_action(corrections.decide, correction_id)
