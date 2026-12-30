from contextlib import contextmanager
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, OperationalError

from app.core.money import to_minor_units
from app.extensions import db
from app.modules.expenses.models import Expense
from app.modules.ledger.payments import Payment
from app.modules.ledger.service import LedgerService
from app.modules.payroll.models import PayrollPeriod, PayrollRecord


@contextmanager
def atomic():
    try:
        yield
        db.session.commit()
    except IntegrityError as error:
        db.session.rollback()
        raise ValueError("Duplicate reference or invalid record.") from error
    except OperationalError as error:
        db.session.rollback()
        raise ValueError("Database unavailable. Retry the request.") from error
    except Exception:
        db.session.rollback()
        raise


def finalize(period_id, actor):
    with atomic():
        changed = db.session.execute(
            update(PayrollPeriod)
            .where(PayrollPeriod.id == period_id, PayrollPeriod.status == "draft")
            .values(status="finalized", finalized_at=datetime.now(timezone.utc),
                    finalized_by_user_id=actor)
        )
        if changed.rowcount != 1:
            raise ValueError("Only draft periods can be finalized.")
        db.session.expire_all()
        period = db.session.get(PayrollPeriod, period_id)
        if not period.records:
            raise ValueError("Cannot finalize empty payroll.")
        for record in period.records:
            if record.net_salary_minor < 0:
                raise ValueError("Resolve negative salaries before finalizing.")
            record.finalized_net_minor = record.net_salary_minor


def pay(model, item_id, account_id, amount, reference, actor):
    try:
        token = UUID(reference).hex
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Invalid payment reference.")
    minor = to_minor_units(amount)
    LedgerService.validate_amount(minor)
    if model not in (PayrollRecord, Expense) or not account_id:
        raise ValueError("Invalid payment details.")

    with atomic():
        # Serialize even when concurrent payments use different treasury accounts.
        LedgerService._lock_accounts([account_id])
        db.session.expire_all()
        item = db.session.get(model, item_id)
        if not item:
            raise ValueError("Payment target not found.")
        if model is PayrollRecord:
            if item.period.status != "finalized" or item.finalized_net_minor is None:
                raise ValueError("Finalize payroll before making payments.")
            kind = "payroll_payment"
            description = f"Payroll {item.period.month:%Y-%m} record #{item.id}"
        else:
            kind = "expense_payment"
            description = f"Expense #{item.id} {item.reference}"
        if minor > item.outstanding_minor:
            raise ValueError("Payment exceeds the outstanding amount.")
        transaction = LedgerService.record_expense(
            account_id, minor, kind, f"{kind}:{token}", description, actor
        )
        item.payments.append(Payment(entry=transaction.entries[0]))
