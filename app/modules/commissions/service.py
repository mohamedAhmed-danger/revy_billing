from datetime import date
from uuid import UUID

from sqlalchemy import select

from app.extensions import db
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import atomic
from app.modules.projects.service import identifier, locked
from app.modules.users.enums import UserRole
from app.modules.users.models import User
from app.modules.employees.models import Employee
from app.modules.projects.models import Audit
from .models import Approval, Payout
from .report import monthly


def verify_actor(actor_id, role):
    user = db.session.get(User, actor_id, populate_existing=True)
    if not user or not user.is_active or user.role != role:
        raise ValueError("Insufficient commission permissions.")


def log(actor_id, event, approval, before, **details):
    db.session.add(Audit(created_by_user_id=actor_id, event=event, before=before,
                         after=dict(approval_id=approval.id, employee_id=approval.employee_id,
                                    month=approval.month.isoformat(), **details)))


def approve(actor, employee_id, form):
    with atomic():
        employee = locked(Employee, employee_id)
        verify_actor(actor.id, UserRole.ADMIN)
        month = date.fromisoformat(form.get("month", ""))
        proposal = offers(monthly(employee.id)).get((employee.id, month))
        if not proposal or proposal["amount"] != identifier(form.get("expected_minor")) or (
                proposal["through"] != identifier(form.get("through"))):
            raise ValueError("Commission balance changed. Review the current amount.")
        approval = Approval(employee_id=employee.id, month=month,
                            approved_by_id=actor.id, amount_minor=proposal["amount"],
                            allocations=proposal["allocations"], through_id=proposal["through"])
        db.session.add(approval)
        db.session.flush()
        log(actor.id, "Commission approved", approval, None, amount_minor=approval.amount_minor,
            through_id=approval.through_id, allocations=approval.allocations)


def available(employee_id):
    return [approval for approval in db.session.scalars(
        select(Approval).filter_by(employee_id=employee_id, invalidated_by_id=None)
        .order_by(Approval.month, Approval.id)
    ) if approval.remaining_minor]


def post_payout(approval, actor_id, account_id, amount, token, record=None, salary_entry=None):
    """The caller owns the writer lock and the surrounding transaction."""
    verify_actor(actor_id, UserRole.ACCOUNTANT)
    if record is not None and record.employee_id != approval.employee_id:
        raise ValueError("Commission belongs to a different employee.")
    remaining = approval.remaining_minor
    if not 0 < amount <= remaining:
        raise ValueError("Commission is no longer available for this amount.")
    tx = LedgerService.record_expense(
        account_id, amount, "commission_payment", f"commission:{token}",
        f"Commission approval #{approval.id} employee #{approval.employee_id} {approval.month:%Y-%m}",
        actor_id
    )
    payout = Payout(entry=tx.entries[0], payroll_record=record,
                    salary_entry_id=salary_entry.id if salary_entry else None)
    approval.payouts.append(payout)
    db.session.flush()
    log(actor_id, "Commission paid", approval, dict(remaining_minor=remaining),
        amount_minor=amount, remaining_minor=remaining-amount, transaction_id=tx.id,
        account_id=account_id, payroll_record_id=payout.payroll_record_id,
        salary_entry_id=payout.salary_entry_id)
    return tx
