from datetime import datetime, timezone

from app.extensions import db


def utcnow():
    return datetime.now(timezone.utc)


class Sync(db.Model):
    __tablename__ = "monitor_syncs"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.ForeignKey("projects.id"), index=True, nullable=False)
    agreement_id = db.Column(db.ForeignKey("agreements.id"), nullable=False)
    actor_id = db.Column(db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    operation = db.Column(db.String(16), nullable=False)
    remote_status = db.Column(db.String(16))
    usage_units = db.Column(db.BigInteger)
    cost_minor = db.Column(db.BigInteger)
    error = db.Column(db.String(120))


class BillingEvent(db.Model):
    __tablename__ = "billing_events"
    id = db.Column(db.Integer, primary_key=True)
    subscription_id = db.Column(db.ForeignKey("subscriptions.id"), index=True, nullable=False)
    actor_id = db.Column(db.ForeignKey("users.id"))
    created_at = db.Column(db.DateTime, default=utcnow, nullable=False)
    effective_on = db.Column(db.Date, nullable=False)
    action = db.Column(db.String(40), nullable=False)
    before = db.Column(db.JSON)
    after = db.Column(db.JSON, nullable=False)


class Period(db.Model):
    __tablename__ = "subscription_periods"
    __table_args__ = (
        db.UniqueConstraint("subscription_id", "due_on"),
        db.CheckConstraint("fee_minor >= 0", name="valid_period_fee"),
        db.CheckConstraint("credit_in_minor >= 0", name="valid_period_credit"),
    )
    id = db.Column(db.Integer, primary_key=True)
    subscription_id = db.Column(db.ForeignKey("subscriptions.id"), nullable=False)
    due_on = db.Column(db.Date, nullable=False)
    next_due = db.Column(db.Date, nullable=False)
    grace_until = db.Column(db.Date, nullable=False)
    fee_minor = db.Column(db.BigInteger, nullable=False)
    credit_in_minor = db.Column(db.BigInteger, nullable=False, default=0, server_default='0')

    waived_on = db.Column(db.Date)
    terms = db.Column(db.JSON, nullable=False)
    payments = db.relationship("SubscriptionPayment", back_populates="period")

    @property
    def funded_minor(self):
        return self.credit_in_minor + self.collected_minor

    @property
    def collected_minor(self):
        return sum(p.entry.amount_minor for p in self.payments if not p.entry.transaction.reversal)


class SubscriptionPayment(db.Model):
    __tablename__ = "subscription_payments"
    id = db.Column(db.Integer, primary_key=True)
    period_id = db.Column(db.ForeignKey("subscription_periods.id"), nullable=False, index=True)
    entry_id = db.Column(db.ForeignKey("ledger_entries.id"), unique=True, nullable=False)
    receipt = db.Column(db.String(80, collation="NOCASE"), unique=True)
    channel = db.Column(db.String(16), nullable=False)
    period = db.relationship("Period", back_populates="payments")
    entry = db.relationship("LedgerEntry")


class Subscription(db.Model):
    __tablename__ = "subscriptions"
    __table_args__ = (
        db.CheckConstraint("anchor_day BETWEEN 1 AND 31", name="valid_anchor"),
        db.CheckConstraint("grace_days >= 0", name="valid_grace"),
    )
    id = db.Column(db.Integer, primary_key=True)
    client_id = db.Column(db.ForeignKey("clients.id"), nullable=False, index=True)
    project_id = db.Column(db.ForeignKey("projects.id"), nullable=False, unique=True)
    started_on = db.Column(db.Date, nullable=False)
    anchor_day = db.Column(db.Integer, nullable=False)
    grace_days = db.Column(db.Integer, nullable=False, default=7)
    suspended_on = db.Column(db.Date)
    client = db.relationship("Client")
    project = db.relationship("Project")
    periods = db.relationship("Period", order_by="Period.due_on.desc()", backref="subscription")
    events = db.relationship("BillingEvent", order_by="BillingEvent.id.desc()")

    @property
    def current(self):
        return self.periods[0]

    @property
    def status(self):
        if self.suspended_on:
            return "suspended"
        if self.current.funded_minor < self.current.fee_minor:
            return "grace"
        return "active"
