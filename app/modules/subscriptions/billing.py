from datetime import date, timedelta
from uuid import UUID

from sqlalchemy import select

from app.core.money import to_minor_units
from app.extensions import db
from app.modules.ledger.service import LedgerService
from app.modules.ledger.settlement import atomic
from app.modules.projects.collections import validate_account
from app.modules.projects.models import Collection
from app.modules.projects.service import audit, identifier, locked, required
from .calendar import renewal
from .models import BillingEvent, Period, Subscription, SubscriptionPayment


def snapshot(sub):
    period = sub.current
    return dict(period=period.id, due_on=str(period.due_on), next_due=str(period.next_due),
                fee_minor=period.fee_minor, collected_minor=period.collected_minor,
                credit_in_minor=period.credit_in_minor,
                anchor=sub.anchor_day, suspended_on=str(sub.suspended_on or ""))


def record_event(sub, action, day, before, actor_id=None):
    db.session.flush()
    db.session.add(BillingEvent(subscription_id=sub.id, action=action, effective_on=day,
                                actor_id=actor_id, before=before, after=snapshot(sub)))


def post(actor, period, account_id, amount, channel, reference, receipt=None):
    validate_account(account_id, channel)
    if receipt and db.session.scalar(select(Collection.id).filter_by(receipt=receipt)):
        raise ValueError("Receipt already used for a project collection.")
    label = "restart credit" if period.waived_on else f"period {period.due_on}"
    tx = LedgerService.record_income(
        account_id, amount, "subscription_payment", reference,
        f"Subscription #{period.subscription_id} {label} via {channel}", actor.id
    )
    period.payments.append(SubscriptionPayment(entry=tx.entries[0], receipt=receipt, channel=channel))
    audit(actor, "Subscription collection", None, dict(
        transaction=tx.id, subscription=period.subscription_id, period=period.id,
        account_id=account_id, amount_minor=amount, channel=channel, receipt=receipt
    ), period.subscription.project_id)
    return tx


def open_period(sub, due_on, terms, grace_end, credit=0):
    sub.client_id = sub.project.current.client_id
    period = Period(due_on=due_on, grace_until=grace_end, credit_in_minor=credit,
                    next_due=renewal(due_on, sub.anchor_day), terms=terms,
                    fee_minor=sum(t["fee_minor"] for t in terms))
    sub.periods.insert(0, period)
    db.session.flush()
    return period


def start(project, actor_id=None):
    day = project.delivered_on
    agreement = project.current
    if not day:
        return None
    sub = Subscription(client_id=agreement.client_id, project=project,
                       started_on=day, anchor_day=day.day, grace_days=7)
    db.session.add(sub)
    open_period(sub, day, [dict(agreement_id=agreement.id, fee_minor=agreement.subscription_minor)],
                day + timedelta(days=sub.grace_days))
    record_event(sub, "Delivery", day, None, actor_id)
    return sub


def suspend(sub, day):
    before = snapshot(sub)
    sub.suspended_on = day
    sub.current.waived_on = day
    record_event(sub, "Suspended", day, before)


def process_due(today=None):
    today = today or date.today()
    ids = db.session.scalars(select(Subscription.id).order_by(Subscription.id)).all()
    for key in ids:
        with atomic():
            sub = locked(Subscription, key)
            advance(sub, today)


def replace_payment(actor, payment, request, reference):
    period = payment.period
    sub = period.subscription
    if payment.entry.amount_minor != request.amount_minor:
        if period.id != sub.current.id:
            raise ValueError("Historical corrections must preserve the amount already carried forward.")
        if request.amount_minor > collectible(sub):
            raise ValueError("Replacement exceeds the current fee.")
    tx = post(actor, period, request.account_id, request.amount_minor, request.channel, reference)
    if period.id == sub.current.id:
        advance(sub, date.today())
    return tx


def pay(actor, key, form, today=None):
    today = today or date.today()
    with atomic():
        sub = locked(Subscription, key)
        advance(sub, today)
        if identifier(form.get("period_id")) != sub.current.id:
            raise ValueError("Period changed. Review the current subscription before paying.")
        amount = to_minor_units(form.get("amount", ""))
        LedgerService.validate_amount(amount)
        token = UUID(form.get("token", "")).hex
        receipt = required(form.get("reference", ""), 80)
        before = snapshot(sub)
        if amount > collectible(sub):
            raise ValueError("Payment exceeds the outstanding subscription amount.")
        period = sub.current
        post(actor, period, identifier(form.get("account_id")), amount,
             form.get("channel"), f"subscription:{token}", receipt)
        record_event(sub, "Restart credit" if sub.suspended_on else "Payment", today, before, actor.id)
        restart_if_funded(sub, today, actor.id)



def collectible(sub):
    target = sub.project.current.subscription_minor if sub.suspended_on else sub.current.fee_minor
    return max(0, target - sub.current.funded_minor)


def restart_if_funded(sub, day, actor_id=None):
    if not sub.suspended_on or collectible(sub):
        return
    before = snapshot(sub)
    credit = sub.current.funded_minor
    sub.suspended_on = None
    sub.anchor_day = day.day
    open_period(sub, day, next_terms(sub), day + timedelta(days=sub.grace_days), credit)
    record_event(sub, "Reactivated", day, before, actor_id)


def advance(sub, today):
    if sub.suspended_on:
        restart_if_funded(sub, today)
        return
    while True:
        period = sub.current
        if period.funded_minor < period.fee_minor:
            if today >= period.grace_until:
                suspend(sub, period.grace_until)
                restart_if_funded(sub, today)
            return
        if today < period.next_due:
            return
        before = snapshot(sub)
        due = period.next_due
        credit = period.funded_minor - period.fee_minor
        open_period(sub, due, next_terms(sub), due + timedelta(days=sub.grace_days), credit)
        record_event(sub, "Renewal", due, before)


def next_terms(sub):
    agreement = sub.project.current
    return [dict(agreement_id=agreement.id, fee_minor=agreement.subscription_minor)]
