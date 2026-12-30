from datetime import date
from urllib.parse import urlsplit

from sqlalchemy import select, update
from werkzeug.utils import secure_filename

from app.core.money import to_minor_units
from app.extensions import db
from app.modules.employees.models import Employee
from app.modules.expenses.models import Expense
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import atomic
from .models import Agreement, Attachment, Audit, Client, Installment, Project, ProjectChange


def audit(actor, event, before, after, project_id=None):
    db.session.add(Audit(created_by_user_id=actor.id, event=event, before=before,
                         after=after, project_id=project_id))


def required(value, limit=255):
    value = value.strip()
    if not 1 <= len(value) <= limit:
        raise ValueError(f"Enter a value between 1 and {limit} characters.")
    return value


def identifier(value):
    try:
        number = int(value)
        if 0 < number < 2**63:
            return number
    except (ValueError, TypeError):
        pass
    raise ValueError("Choose a valid record.")


def locked(model, key):
    # SQLite holds the writer lock until commit. Refresh cached state after waiting.
    key = identifier(key)
    db.session.execute(update(model).where(model.id == key).values(id=model.id)
                       .execution_options(synchronize_session=False))
    db.session.expire_all()
    item = db.session.get(model, key)
    if not item:
        raise ValueError("Record not found.")
    return item


def create_client(actor, form):
    with atomic():
        name = required(form.get("name", ""), 150)
        contact = form.get("contact", "").strip()
        if len(contact) > 200:
            raise ValueError("Contact details are too long.")
        client = Client(name=name, contact=contact, created_by_user_id=actor.id)
        db.session.add(client)
        db.session.flush()
        audit(actor, "Client created", None, dict(id=client.id, name=name, contact=contact))


def terms(form, rate):
    client_id = identifier(form.get("client_id"))
    if not db.session.get(Client, client_id):
        raise ValueError("Client not found.")
    endpoint = form.get("endpoint", "").strip()
    if endpoint:
        url = urlsplit(endpoint)
        if (len(endpoint) > 500 or url.scheme != "https" or not url.hostname
                or url.username is not None or url.query or url.fragment
                or any(c.isspace() for c in endpoint) or "\\" in endpoint):
            raise ValueError("Enter an HTTPS endpoint without credentials, query or fragment.")
    price = to_minor_units(form.get("price", ""))
    LedgerService.validate_amount(price)
    return dict(client_id=client_id, name=required(form.get("name", ""), 150),
                price_minor=price, commission_bps=rate, plan=schedule(form, price), endpoint=endpoint,
                subscription_minor=to_minor_units(form.get("subscription", "")))


def attach(actor, project_id, files, change_id=None):
    names = []
    for upload in files:
        if not upload.filename:
            continue
        name = secure_filename(upload.filename) or "attachment"
        data = upload.read()
        if not data or len(name) > 200:
            raise ValueError("Check the attachment name and file size.")
        db.session.add(Attachment(project_id=project_id, change_id=change_id,
                                  created_by_user_id=actor.id, filename=name, content=data))
        names.append(name)
    return names


def link_expense(actor, expense_id, form):
    with atomic():
        expense = locked(Expense, expense_id)
        if expense.project_id or not expense.project_reference:
            raise ValueError("Only unmatched legacy project expenses may be linked.")
        project_id = identifier(form.get("project_id"))
        if not db.session.get(Project, project_id):
            raise ValueError("Project not found.")
        expense.project_id = project_id
        audit(actor, "Legacy expense linked", dict(reference=expense.project_reference),
              dict(expense_id=expense.id, project_id=project_id), project_id)


STATUSES = ("submitted", "in_progress", "delivered", "on_hold", "completed")


def set_status(actor, project_id, form):
    with atomic():
        project = locked(Project, project_id)
        status = form.get("status")
        if status not in STATUSES or project.status == status:
            raise ValueError("Select a different operational status.")
        before = dict(status=project.status, delivered_on=str(project.delivered_on or ""))
        if status == "delivered" and not project.delivered_on:
            project.delivered_on = date.today()
            from app.modules.subscriptions import installed
            if installed():
                from app.modules.subscriptions.billing import start
                start(project, actor.id)
        if status == "completed" and not project.delivered_on:
            raise ValueError("Record delivery first.")
        project.status = status
        audit(actor, "Status changed", before, dict(status=status,
              delivered_on=str(project.delivered_on or "")), project.id)


def request_change(actor, project_id, form, files):
    with atomic():
        project = locked(Project, project_id)
        if project.created_by_user_id != actor.id:
            raise ValueError("Only the submitting salesperson may request changes.")
        if identifier(form.get("base_id")) != project.current.id:
            raise ValueError("Agreement changed. Reload before submitting.")
        proposed = terms(form, project.current.commission_bps)
        validate_revision(project, proposed["plan"])
        change = ProjectChange(project_id=project.id, created_by_user_id=actor.id,
                               proposed=proposed, base_id=project.current.id,
                               reason=required(form.get("reason", "")))
        db.session.add(change)
        db.session.flush()
        names = attach(actor, project.id, files, change.id)
        if not names and proposed == project.current.snapshot():
            raise ValueError("No changes were submitted.")
        audit(actor, "Change submitted", project.current.snapshot(),
              dict(change=change.id, terms=proposed, attachments=names, reason=change.reason,
                   state=change.state), project.id)


def review(actor, project_id, change_id, form):
    with atomic():
        project = locked(Project, project_id)
        change = db.session.get(ProjectChange, identifier(change_id))
        if not change or change.project_id != project.id or change.state != actor.role.value:
            raise ValueError("Request is not awaiting your approval.")
        if actor.id == change.created_by_user_id:
            raise ValueError("An independent reviewer is required.")
        decision = form.get("decision")
        before = dict(change=change.id, state=change.state, terms=project.current.snapshot())
        if decision == "reject":
            change.state = "rejected"
        elif decision == "approve":
            if project.current.id != change.base_id:
                raise ValueError("Superseded agreement. Reject and request a fresh proposal.")
            origins = validate_revision(project, change.proposed["plan"])
            if change.state == "accountant":
                change.state = "admin"
            else:
                from app.modules.subscriptions import billing, installed
                sub = (db.session.scalar(select(billing.Subscription).filter_by(project_id=project.id))
                       if installed() else None)
                if sub:
                    billing.advance(sub, date.today())
                revision = agreement(actor, change.proposed)
                for row in revision.installments:
                    row.origin_id = origins.get(row.sequence)
                project.agreements.insert(0, revision)
                if sub and sub.suspended_on:
                    db.session.flush()
                    billing.restart_if_funded(sub, date.today(), actor.id)
                change.state = "approved"
        else:
            raise ValueError("Invalid review decision.")
        audit(actor, "Change reviewed", before, dict(change=change.id, state=change.state,
              terms=project.current.snapshot()), project.id)


def schedule(form, price):
    mode = form.get("plan", "50")
    if mode in ("50", "70", "100"):
        first = price * int(mode) // 100
        rows = [("Upfront" if mode == "100" else "Deposit", first, "upfront", None)]
        if mode != "100":
            rows.append(("Delivery", price - first, "delivery", None))
    elif mode == "custom":
        rows = []
        for name, amount, condition, due in zip(
                form.getlist("row_name"), form.getlist("row_amount"),
                form.getlist("condition"), form.getlist("due_date"), strict=True):
            if condition not in ("upfront", "delivery", "milestone", "date"):
                raise ValueError("Invalid due condition.")
            minor = to_minor_units(amount)
            LedgerService.validate_amount(minor)
            rows.append((required(name, 100), minor, condition,
                         date.fromisoformat(due).isoformat() if condition == "date" else None))
    else:
        raise ValueError("Invalid payment plan.")
    if not rows or sum(row[1] for row in rows) != price:
        raise ValueError("Installments must total the exact implementation fee.")
    return [dict(sequence=i, name=name, amount_minor=minor, condition=condition, due_date=due)
            for i, (name, minor, condition, due) in enumerate(rows, 1)]


def agreement(actor, values):
    fields = dict(values)
    rows = fields.pop("plan")
    return Agreement(created_by_user_id=actor.id, installments=[Installment(**r) for r in rows],
                     **fields)


def create_project(actor, form, files):
    with atomic():
        if not actor.employee:
            raise ValueError("Ask Admin to link your Sales user to an active employee.")
        employee = locked(Employee, actor.employee.id)
        if not employee.is_active or employee.user_id != actor.id:
            raise ValueError("An active linked employee is required.")
        values = terms(form, employee.commission_rate_bps)
        project = Project(created_by_user_id=actor.id, salesperson_id=employee.id,
                          agreements=[agreement(actor, values)])
        db.session.add(project)
        db.session.flush()
        names = attach(actor, project.id, files)
        audit(actor, "Project submitted", None, dict(terms=values, attachments=names,
              salesperson=employee.id, status=project.status), project.id)


def validate_revision(project, plan):
    """Run under the project write lock at submission and both approval stages."""
    origins = {}
    for old in project.current.installments:
        paid = project.collected(old.sequence)
        if not paid:
            continue
        if old.sequence > len(plan):
            raise ValueError("A collected installment cannot be removed.")
        row = plan[old.sequence - 1]
        if row["amount_minor"] < paid:
            raise ValueError("The new amount is below the collected balance.")
        if (row["sequence"], row["name"], row["condition"], row["due_date"]) != (
                old.sequence, old.name, old.condition, old.due_date):
            raise ValueError("Keep the sequence, name and due terms of collected installments.")
        origins[old.sequence] = old.identity
    return origins
