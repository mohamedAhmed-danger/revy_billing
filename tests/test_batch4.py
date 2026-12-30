from datetime import date
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.extensions import db
from app.modules.commissions.models import Approval, Earning, Payout
from app.modules.employees.models import Employee
from app.modules.ledger.models import FinancialTransaction
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import atomic, finalize, pay
from app.modules.payroll.models import PayrollRecord
from app.modules.payroll.service import PayrollService
from app.modules.projects import collections, corrections
from app.modules.projects.models import Audit, Project
from app.modules.users.models import User
from test_batch2 import approve_plan, login, proposal, ready, receipt
from test_batch3 import payment


def earnings():
    return db.session.scalars(select(Earning).order_by(Earning.id)).all()


def collect(amount="40", row=1, project=1):
    collections.collect(db.session.get(User, 1), project, receipt(row, amount))


def correct(transaction_id, amount, row=1):
    corrections.propose(db.session.get(User, 1), transaction_id,
                        receipt(row, amount, reason="Corrected receipt"))
    from app.modules.projects.models import Correction
    key = db.session.scalar(select(Correction.id).filter_by(original_id=transaction_id, state="pending"))
    corrections.decide(db.session.get(User, 2), key, {"decision": "approve"})


def test_cumulative_earnings_and_agreement_history(app, ready):
    with app.app_context():
        collect("0.07")
        assert earnings()[0].amount_minor == 1
        project = db.session.get(Project, 1)
        db.session.get(Employee, 1).commission_rate_bps = 2000
        db.session.commit()
        approve_plan(project, proposal(name="Updated", base_id=1, reason="Rename"))
        collect("0.07", project.current.installments[0].id)
        collect("39.86", project.current.installments[1].id)
        rows = earnings()
        assert [e.amount_minor for e in rows] == [1, 0, 289]
        assert [e.agreement_id for e in rows] == [1, 2, 2]
        assert {e.rate_bps for e in rows} == {725}
        assert {e.employee_id for e in rows} == {1}
        assert sum(e.amount_minor for e in rows) == 290
        assert not db.session.scalar(select(Approval))
        assert LedgerService.get_balance(2) == 4000


def test_subscription_and_transfer_excluded(app, ready):
    login(ready, 2)
    ready.post("/projects/1/status", data={"status": "delivered"})
    login(ready, 1)
    ready.post("/subscriptions/1/payments", data=payment())
    with app.app_context():
        with atomic():
            LedgerService.transfer(1, 2, 100, "move", "Transfer", 1)
        assert LedgerService.get_balance(2) == 950
        assert earnings() == []


def test_signed_correction_and_failed_replacement(app, ready):
    with app.app_context():
        collect()
        with pytest.raises(ValueError, match="remaining"):
            correct(2, "51")
        assert len(earnings()) == 1 and LedgerService.get_balance(2) == 4000
        corrections.decide(db.session.get(User, 2), 1, {"decision": "reject"})
        correct(2, "20")
        rows = earnings()
        assert [e.basis_minor for e in rows] == [4000, -4000, 2000]
        assert [e.amount_minor for e in rows] == [290, -290, 145]
        assert rows[0].collection_id == rows[1].collection_id != rows[2].collection_id
        assert rows[1].entry.transaction.reversal_of_id == 2
        assert rows[0].entry.transaction.reversal.id == rows[1].entry.transaction_id
        assert LedgerService.get_balance(2) == 2000


def test_ledger_reversal_uses_original_rate(app, ready):
    with app.app_context():
        collect()
        db.session.get(Employee, 1).commission_rate_bps = 0
        db.session.commit()
        with atomic():
            LedgerService.reverse(db.session.get(FinancialTransaction, 2), 2, "Approved return")
        assert [e.amount_minor for e in earnings()] == [290, -290]
        assert not db.session.scalar(select(Payout))
