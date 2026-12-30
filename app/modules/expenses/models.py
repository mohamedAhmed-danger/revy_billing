from datetime import datetime, timezone

from app.extensions import db
from app.modules.ledger.payments import Payable


class Created:
    id = db.Column(db.Integer, primary_key=True)
    created_by_user_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class ExpenseCategory(Created, db.Model):
    __tablename__ = "expense_categories"
    name = db.Column(db.String(80, collation="NOCASE"), nullable=False, unique=True)


class Expense(Created, Payable, db.Model):
    __tablename__ = "expenses"
    __table_args__ = (db.CheckConstraint("amount_minor > 0", name="positive_expense"),)

    reference = db.Column(db.String(100, collation="NOCASE"), unique=True, nullable=False)
    category_id = db.Column(db.ForeignKey("expense_categories.id"), nullable=False)
    project_id = db.Column(db.ForeignKey("projects.id"))
    project = db.relationship("Project")
    project_reference = db.Column(db.String(100))
    description = db.Column(db.String(255), nullable=False)
    incurred_on = db.Column(db.Date, nullable=False)
    amount_minor = db.Column(db.BigInteger, nullable=False)
    category = db.relationship("ExpenseCategory")
    payments = db.relationship("Payment", order_by="Payment.entry_id")

    @property
    def outstanding_minor(self):
        return self.amount_minor - self.paid_minor
