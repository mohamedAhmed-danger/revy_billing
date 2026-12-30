from sqlalchemy import select

from app.core.money import to_minor_units
from app.extensions import db
from app.modules.expenses.models import Expense
from app.modules.ledger.models import FinancialTransaction
from app.modules.ledger.payments import Payment
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import atomic
from app.modules.payroll.models import PayrollRecord, SalaryAdvance
from app.modules.subscriptions.models import SubscriptionPayment
from .collections import post, validate_account
from .models import Collection, Correction, Project
from .service import audit, identifier, locked, required

TYPES = ("subscription_payment", "project_payment", "expense_payment", "payroll_payment", "transfer", "salary_advance")


def source(tx):
    if not tx or tx.transaction_type not in TYPES or tx.reversal:
        raise ValueError("Select an unreversed payment or transfer.")
    if tx.transaction_type == "subscription_payment":
        payment = db.session.scalar(select(SubscriptionPayment).filter_by(entry_id=tx.entries[0].id))
        if not payment:
            raise ValueError("Missing subscription payment.")
        return payment
    if tx.transaction_type == "project_payment":
        receipt = db.session.scalar(select(Collection).filter_by(entry_id=tx.entries[0].id))
        if not receipt:
            raise ValueError("Missing collection allocation.")
        return db.session.get(Project, receipt.project_id)
    if tx.transaction_type == "salary_advance":
        advance = db.session.scalar(select(SalaryAdvance).filter_by(financial_transaction_id=tx.id))
        if not advance:
            raise ValueError("Missing advance.")
        return advance
    if tx.transaction_type == "transfer":
        return None
    link = db.session.get(Payment, tx.entries[0].id)
    if not link:
        raise ValueError("Missing payment allocation.")
    if link.expense_id:
        return db.session.get(Expense, link.expense_id)
    return db.session.get(PayrollRecord, link.payroll_record_id)


def snapshot(tx):
    return dict(transaction=tx.id, type=tx.transaction_type,
                entries=[dict(account=e.account_id, amount_minor=e.amount_minor) for e in tx.entries])


def propose(actor, tx_id, form):
    with atomic():
        account_id = identifier(form.get("account_id"))
        LedgerService._lock_accounts([account_id])
        db.session.expire_all()
        tx = db.session.get(FinancialTransaction, identifier(tx_id))
        item = source(tx)
        if db.session.scalar(select(Correction.id).filter_by(original_id=tx.id, state="pending")):
            raise ValueError("A correction is already pending.")
        minor = to_minor_units(form.get("amount", ""))
        LedgerService.validate_amount(minor)
        channel = form.get("channel") if isinstance(item, Project) else "direct"
        if isinstance(item, SubscriptionPayment):
            channel = form.get("channel", item.channel)
        validate_account(account_id, channel)
        installment_id = destination_id = None
        if isinstance(item, Project):
            installment_id = identifier(form.get("installment_id"))
            if not any(i.id == installment_id for i in item.current.installments):
                raise ValueError("Choose a current installment.")
        if tx.transaction_type == "transfer":
            destination_id = identifier(form.get("destination_id"))
            validate_account(destination_id, "direct")
            if destination_id == account_id:
                raise ValueError("Choose different accounts.")
        correction = Correction(original_id=tx.id, account_id=account_id, amount_minor=minor,
                                installment_id=installment_id, channel=channel,
                                destination_id=destination_id, created_by_user_id=actor.id,
                                reason=required(form.get("reason", "")))
        db.session.add(correction)
        db.session.flush()
        audit(actor, "Correction requested", snapshot(tx), dict(
            correction=correction.id, account_id=account_id, destination_id=destination_id,
            amount_minor=minor, channel=channel, installment_id=installment_id,
            reason=correction.reason, state="pending"), item.id if isinstance(item, Project) else None)


def replace(actor, request, item):
    tx = request.original
    amount, account = request.amount_minor, request.account_id
    ref = f"replacement:{tx.id}"
    description = f"Replacement for #{tx.id} {tx.transaction_type}"
    if isinstance(item, SubscriptionPayment):
        from app.modules.subscriptions.billing import replace_payment
        return replace_payment(actor, item, request, ref)
    if isinstance(item, Project):
        return post(actor, item, request.installment_id, request.channel, account, amount, ref)
    if tx.transaction_type == "transfer":
        return LedgerService.transfer(account, request.destination_id, amount, ref, description, actor.id)
    if isinstance(item, SalaryAdvance):
        if amount < item.allocated_minor:
            raise ValueError("Replacement is below allocated advances.")
    elif amount > item.outstanding_minor:
        raise ValueError("Replacement exceeds the outstanding amount.")
    new = LedgerService.record_expense(account, amount, tx.transaction_type, ref, description, actor.id)
    if isinstance(item, SalaryAdvance):
        # The advance is the current obligation. Both ledger postings remain immutable.
        item.amount_minor = amount
        item.account_id = account
        item.financial_transaction_id = new.id
    else:
        item.payments.append(Payment(entry=new.entries[0]))
    return new


def decide(actor, correction_id, form):
    with atomic():
        correction = locked(Correction, correction_id)
        if correction.state != "pending" or actor.id == correction.created_by_user_id:
            raise ValueError("Correction requires independent review and must still be pending.")
        tx = correction.original
        item = source(tx)
        before = dict(correction=correction.id, state="pending", **snapshot(tx))
        if form.get("decision") == "reject":
            correction.state = "rejected"
            after = dict(correction=correction.id, state=correction.state)
        elif form.get("decision") == "approve":
            reversal = LedgerService.reverse(tx, actor.id, correction.reason)
            # Reload balances and allocations including the uncommitted reversal.
            db.session.expire_all()
            new = replace(actor, correction, item)
            correction.replacement_id = new.id
            correction.state = "approved"
            after = dict(correction=correction.id, state=correction.state,
                         reversal=reversal.id, **snapshot(new))
        else:
            raise ValueError("Choose approve or reject.")
        audit(actor, "Correction reviewed", before, after, item.id if isinstance(item, Project) else None)
