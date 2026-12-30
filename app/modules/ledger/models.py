
from datetime import datetime, timezone

from app.extensions import db


class FinancialTransaction(db.Model):

    __tablename__ = "financial_transactions"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    transaction_type = db.Column(
        db.String(50),
        nullable=False,
        index=True
    )

    reference = db.Column(
        db.String(120),
        nullable=False,
        unique=True
    )

    description = db.Column(
        db.String(255),
        nullable=False
    )

    occurred_on = db.Column(
        db.Date,
        nullable=False,
        index=True
    )

    created_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    reversal_of_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "financial_transactions.id",
            ondelete="RESTRICT"
        ),
        nullable=True,
        unique=True
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    reversal = db.relationship(
        "FinancialTransaction", uselist=False, foreign_keys=[reversal_of_id]
    )
    created_by = db.relationship("User")

    entries = db.relationship(
        "LedgerEntry",
        back_populates="transaction"
    )


class LedgerEntry(db.Model):

    __tablename__ = "ledger_entries"

    __table_args__ = (

        db.CheckConstraint(
            "amount_minor != 0",
            name="non_zero_amount"
        ),

        db.UniqueConstraint(
            "transaction_id",
            "account_id",
            name="uq_ledger_transaction_account"
        ),

    )

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    transaction_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "financial_transactions.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "treasury_accounts.id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        index=True
    )

    amount_minor = db.Column(
        db.BigInteger,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    transaction = db.relationship(
        "FinancialTransaction",
        back_populates="entries"
    )

    account = db.relationship(
        "TreasuryAccount"
    )
