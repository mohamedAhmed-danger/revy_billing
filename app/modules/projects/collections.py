from uuid import UUID

from app.core.money import to_minor_units
from app.extensions import db
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import atomic
from app.modules.treasury.models import TreasuryAccount
from .models import Collection, Project
from .service import audit, identifier, locked, required


def validate_account(account_id, channel):
    account = db.session.get(TreasuryAccount, account_id)
    if not account or not account.is_active or account.kind == "instapay":
        raise ValueError("Select an active treasury account.")
    if channel not in ("direct", "instapay") or (channel == "instapay" and account.kind != "bank"):
        raise ValueError("InstaPay must post to a bank account.")


def post(actor, project, installment_id, channel, account_id, amount, reference, receipt=None):
    validate_account(account_id, channel)
    from app.modules.subscriptions import installed
    if receipt and installed():
        from app.modules.subscriptions.models import SubscriptionPayment
        if db.session.scalar(db.select(SubscriptionPayment.id).filter_by(receipt=receipt)):
            raise ValueError("Receipt already used for a subscription payment.")
    installment_id = identifier(installment_id)
    row = next((i for i in project.current.installments if i.id == installment_id), None)
    if not row or amount > row.amount_minor - project.collected(row.sequence):
        raise ValueError("Invalid installment or payment exceeds the remaining balance.")
    tx = LedgerService.record_income(account_id, amount, "project_payment", reference,
                                     f"Project #{project.id} installment {row.sequence} via {channel}", actor.id)
    collection = Collection(project_id=project.id, agreement_id=project.current.id,
                            entry_id=tx.entries[0].id, installment_id=row.id,
                            channel=channel, receipt=receipt)
    db.session.add(collection)
    db.session.flush()
    from app.modules.commissions.earnings import record
    record(collection, tx.entries[0])
    audit(actor, "Project collection", None, dict(transaction=tx.id, installment_id=row.id,
          account_id=account_id, channel=channel, amount_minor=amount, receipt=receipt,
          agreement=project.current.id), project.id)
    return tx


def collect(actor, project_id, form):
    with atomic():
        project = locked(Project, project_id)
        token = UUID(form.get("token", "")).hex
        post(actor, project, form.get("installment_id"), form.get("channel"),
             identifier(form.get("account_id")), to_minor_units(form.get("amount", "")),
             f"collection:{token}", required(form.get("reference", ""), 80))
