from app.extensions import db


class Payable:
    @property
    def paid_minor(self):
        return sum(-payment.entry.amount_minor for payment in self.payments
                   if not payment.entry.transaction.reversal)


class Payment(db.Model):
    """One outgoing ledger entry settles exactly one obligation."""
    __tablename__ = "payments"
    __table_args__ = (
        db.CheckConstraint(
            "(expense_id IS NULL) != (payroll_record_id IS NULL)", name="one_obligation"
        ),
    )
    entry_id = db.Column(db.ForeignKey("ledger_entries.id"), primary_key=True, autoincrement=False)
    expense_id = db.Column(db.ForeignKey("expenses.id"), index=True)
    payroll_record_id = db.Column(db.ForeignKey("payroll_records.id"), index=True)
    entry = db.relationship("LedgerEntry", lazy="joined")
