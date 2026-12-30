"""Monthly commission reporting from signed earning and approval history."""
from dataclasses import dataclass, field
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import joinedload, selectinload

from app.extensions import db
from app.modules.ledger.models import LedgerEntry
from .models import Approval, Earning, Payout


@dataclass
class Month:
    employee: object
    month: date
    earnings: list = field(default_factory=list)
    approvals: list = field(default_factory=list)
    allocated_minor: int = 0

    @property
    def basis_minor(self):
        return sum(e.basis_minor for e in self.earnings)

    @property
    def earned_minor(self):
        return sum(e.amount_minor for e in self.earnings)

    @property
    def pending_minor(self):
        return self.earned_minor - self.allocated_minor

    @property
    def approved_minor(self):
        return sum(a.remaining_minor for a in self.approvals)

    @property
    def paid_minor(self):
        return sum(a.paid_minor for a in self.approvals)


def monthly(employee_id=None):
    movements = select(Earning).options(
        joinedload(Earning.employee), joinedload(Earning.agreement), joinedload(Earning.entry)
    ).order_by(Earning.occurred_on, Earning.id)
    approvals = select(Approval).options(
        selectinload(Approval.payouts).joinedload(Payout.entry).joinedload(LedgerEntry.transaction)
    ).order_by(Approval.id)
    if employee_id is not None:
        movements = movements.filter_by(employee_id=employee_id)
        approvals = approvals.filter_by(employee_id=employee_id)
    rows = {}
    for movement in db.session.scalars(movements):
        key = movement.employee_id, movement.occurred_on.replace(day=1)
        rows.setdefault(key, Month(movement.employee, key[1])).earnings.append(movement)
    for approval in db.session.scalars(approvals):
        row = rows[approval.employee_id, approval.month]
        row.approvals.append(approval)
        if approval.invalidated_by_id:
            row.allocated_minor += approval.paid_minor
            continue
        for month, amount in approval.allocations.items():
            rows[approval.employee_id, date.fromisoformat(month)].allocated_minor += amount
    return rows
