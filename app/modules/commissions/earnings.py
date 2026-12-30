"""Record signed commission movements inside the receipt's ledger transaction."""
from sqlalchemy import select

from app.extensions import db
from app.modules.projects.models import Agreement, Audit, Collection, Project
from . import installed
from .models import Earning


def record(collection, entry):
    if not installed():
        return
    agreement = db.session.get(Agreement, collection.agreement_id)
    project = db.session.get(Project, collection.project_id)
    if agreement.project_id != project.id:
        raise ValueError("Collection does not match its agreement.")
    # Sum exact numerators before rounding. The project writer lock is held by
    # collection posting or the ledger reversal. Never consult today's employee rate.
    previous = sum(basis * rate for basis, rate in db.session.execute(
        select(Earning.basis_minor, Earning.rate_bps).where(Earning.project_id == project.id)
    ))
    updated = previous + entry.amount_minor * agreement.commission_bps
    if updated < 0:
        raise ValueError("Reversal exceeds the recorded commission basis.")
    tx = entry.transaction
    delta = rounded(updated) - rounded(previous)
    earning = Earning(entry_id=entry.id, collection_id=collection.id,
                      project_id=project.id, agreement_id=agreement.id,
                      employee_id=project.salesperson_id, occurred_on=tx.occurred_on,
                      rate_bps=agreement.commission_bps, basis_minor=entry.amount_minor,
                      amount_minor=delta)
    db.session.add(earning)
    db.session.flush()
    db.session.add(Audit(
        created_by_user_id=tx.created_by_user_id, project_id=project.id,
        event="Commission reversal" if tx.reversal_of_id else "Commission earned",
        before=dict(project_earned_minor=rounded(previous)),
        after=dict(project_earned_minor=rounded(updated), earning_id=earning.id,
                   employee_id=earning.employee_id, transaction_id=tx.id,
                   agreement_id=agreement.id, rate_bps=earning.rate_bps,
                   basis_minor=earning.basis_minor, commission_minor=delta)
    ))
    return earning


def reverse_collection(original, reversal):
    if original.transaction_type != "project_payment" or not installed():
        return
    collection = db.session.scalar(select(Collection).filter_by(entry_id=original.entries[0].id))
    if collection:
        return record(collection, reversal.entries[0])
