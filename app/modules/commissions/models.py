from datetime import datetime, timezone

from app.extensions import db


class Earning(db.Model):
    """One immutable signed movement per eligible collection or reversal."""
    __tablename__ = "commission_earnings"
    __table_args__ = (
        db.CheckConstraint("rate_bps BETWEEN 0 AND 10000", name="earning_rate"),
        db.CheckConstraint("basis_minor != 0", name="earning_basis"),
        db.Index("ix_commission_employee_date", "employee_id", "occurred_on"),
    )
    id = db.Column(db.Integer, primary_key=True)
    entry_id = db.Column(db.ForeignKey("ledger_entries.id"), unique=True, nullable=False)
    collection_id = db.Column(db.ForeignKey("project_collections.id"), nullable=False)
    employee_id = db.Column(db.ForeignKey("employees.id"), nullable=False)
    project_id = db.Column(db.ForeignKey("projects.id"), index=True, nullable=False)
    agreement_id = db.Column(db.ForeignKey("agreements.id"), nullable=False)
    occurred_on = db.Column(db.Date, nullable=False)
    rate_bps = db.Column(db.Integer, nullable=False)
    basis_minor = db.Column(db.BigInteger, nullable=False)
    amount_minor = db.Column(db.BigInteger, nullable=False)
    entry = db.relationship("LedgerEntry")
    employee = db.relationship("Employee")
    agreement = db.relationship("Agreement")


class Approval(db.Model):
    __tablename__ = "commission_approvals"
    __table_args__ = (
        db.CheckConstraint("amount_minor > 0", name="positive_commission_approval"),
        db.Index("ix_commission_employee_month", "employee_id", "month"),
    )
    id = db.Column(db.Integer, primary_key=True)
    employee_id = db.Column(db.ForeignKey("employees.id"), nullable=False)
    month = db.Column(db.Date, nullable=False)
    amount_minor = db.Column(db.BigInteger, nullable=False)
    through_id = db.Column(db.ForeignKey("commission_earnings.id"), nullable=False)
    allocations = db.Column(db.JSON, nullable=False)
    approved_by_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    approved_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))
    invalidated_by_id = db.Column(db.ForeignKey("commission_earnings.id"))
    employee = db.relationship("Employee")
    approver = db.relationship("User")
    payouts = db.relationship("Payout", order_by="Payout.id")

    @property
    def paid_minor(self):
        return sum(-p.entry.amount_minor for p in self.payouts if not p.entry.transaction.reversal)

    @property
    def remaining_minor(self):
        return 0 if self.invalidated_by_id else self.amount_minor - self.paid_minor


class Payout(db.Model):
    __tablename__ = "commission_payouts"
    id = db.Column(db.Integer, primary_key=True)
    approval_id = db.Column(db.ForeignKey("commission_approvals.id"), nullable=False, index=True)
    entry_id = db.Column(db.ForeignKey("ledger_entries.id"), nullable=False, unique=True)
    payroll_record_id = db.Column(db.ForeignKey("payroll_records.id"), index=True)
    salary_entry_id = db.Column(db.ForeignKey("payments.entry_id"))
    entry = db.relationship("LedgerEntry")
    approval = db.relationship("Approval", back_populates="payouts")
    payroll_record = db.relationship("PayrollRecord")
