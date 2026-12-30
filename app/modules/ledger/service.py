
from datetime import date

from sqlalchemy import select, func, update

from app.extensions import db

from app.modules.treasury.models import TreasuryAccount

from app.modules.ledger.models import (
    FinancialTransaction,
    LedgerEntry
)


class LedgerService:

    INCOME_TYPES = {
        "project_payment",
        "subscription_payment"
    }

    EXPENSE_TYPES = {
        "payroll_payment",
        "salary_advance",
        "commission_payment",
        "expense_payment"
    }

    @staticmethod
    def validate_amount(amount_minor: int):

        if type(amount_minor) is not int:
            raise ValueError("Amount must be an integer.")

        if amount_minor <= 0:
            raise ValueError(
                "Amount must be greater than zero."
            )

    @staticmethod
    def get_balance(account_id: int):

        balance = db.session.scalar(
            select(
                func.coalesce(
                    func.sum(LedgerEntry.amount_minor),
                    0
                )
            )
            .where(
                LedgerEntry.account_id == account_id
            )
        )

        return int(balance)

    @staticmethod
    def _lock_accounts(account_ids):

        # Acquire SQLite's write lock before checking balances.

        db.session.execute(

            update(TreasuryAccount)

            .where(
                TreasuryAccount.id.in_(account_ids)
            )

            .values(
                is_active=TreasuryAccount.is_active
            )

            .execution_options(
                synchronize_session=False
            )

        )

    @classmethod
    def _post_transaction(
        cls,
        transaction_type: str,
        reference: str,
        description: str,
        created_by_user_id: int,
        entries: dict[int, int],
        reversal_of_id=None
    ):

        reference = reference.strip()
        description = description.strip()

        if not reference or len(reference) > 120:
            raise ValueError("Invalid transaction reference.")

        if not description or len(description) > 255:
            raise ValueError("Invalid transaction description.")

        if not entries:
            raise ValueError("Ledger entries are required.")

        for amount in entries.values():

            if type(amount) is not int or amount == 0:
                raise ValueError("Invalid ledger amount.")

        account_ids = sorted(entries.keys())

        cls._lock_accounts(account_ids)

        existing_transaction = db.session.scalar(
            select(FinancialTransaction)
            .where(
                FinancialTransaction.reference == reference
            )
        )

        if existing_transaction:
            raise ValueError(
                "Transaction reference already exists."
            )

        accounts = db.session.execute(
            select(
                TreasuryAccount.id,
                TreasuryAccount.account_type,
                TreasuryAccount.is_active
            )
            .where(
                TreasuryAccount.id.in_(account_ids)
            )
        ).all()

        if len(accounts) != len(account_ids):
            raise ValueError("Treasury account not found.")

        for account_id, account_type, is_active in accounts:
            if account_type == "instapay":
                raise ValueError("Legacy InstaPay account requires reconciliation.")

            if not is_active:
                raise ValueError(
                    f"Account {account_id} is inactive."
                )

            amount = entries[account_id]

            if amount < 0:

                available_balance = cls.get_balance(
                    account_id
                )

                if available_balance + amount < 0:
                    raise ValueError(
                        "Insufficient account balance."
                    )

        transaction = FinancialTransaction(
            transaction_type=transaction_type,
            reference=reference,
            description=description,
            occurred_on=date.today(),
            reversal_of_id=reversal_of_id,
            created_by_user_id=created_by_user_id
        )

        db.session.add(transaction)
        db.session.flush()

        for account_id, amount in entries.items():

            entry = LedgerEntry(
                transaction_id=transaction.id,
                account_id=account_id,
                amount_minor=amount
            )

            db.session.add(entry)

        db.session.flush()

        return transaction

    @classmethod
    def record_opening_balance(
        cls,
        account_id: int,
        amount_minor: int,
        description: str,
        created_by_user_id: int
    ):

        cls.validate_amount(amount_minor)

        return cls._post_transaction(
            transaction_type="opening_balance",
            reference=f"opening:{account_id}",
            description=description,
            created_by_user_id=created_by_user_id,
            entries={
                account_id: amount_minor
            }
        )

    @classmethod
    def record_income(
        cls,
        account_id: int,
        amount_minor: int,
        transaction_type: str,
        reference: str,
        description: str,
        created_by_user_id: int
    ):

        cls.validate_amount(amount_minor)

        if transaction_type not in cls.INCOME_TYPES:
            raise ValueError("Invalid income type.")

        return cls._post_transaction(
            transaction_type=transaction_type,
            reference=reference,
            description=description,
            created_by_user_id=created_by_user_id,
            entries={
                account_id: amount_minor
            }
        )

    @classmethod
    def record_expense(
        cls,
        account_id: int,
        amount_minor: int,
        transaction_type: str,
        reference: str,
        description: str,
        created_by_user_id: int
    ):

        cls.validate_amount(amount_minor)

        if transaction_type not in cls.EXPENSE_TYPES:
            raise ValueError("Invalid expense type.")

        return cls._post_transaction(
            transaction_type=transaction_type,
            reference=reference,
            description=description,
            created_by_user_id=created_by_user_id,
            entries={
                account_id: -amount_minor
            }
        )

    @classmethod
    def transfer(
        cls,
        from_account_id: int,
        to_account_id: int,
        amount_minor: int,
        reference: str,
        description: str,
        created_by_user_id: int
    ):

        cls.validate_amount(amount_minor)

        if from_account_id == to_account_id:
            raise ValueError(
                "Cannot transfer to the same account."
            )

        return cls._post_transaction(
            transaction_type="transfer",
            reference=reference,
            description=description,
            created_by_user_id=created_by_user_id,
            entries={
                from_account_id: -amount_minor,
                to_account_id: amount_minor
            }
        )


    @classmethod
    def reverse(cls, original, actor_id, reason):
        if original.reversal_of_id or original.reversal:
            raise ValueError("Transaction has already been reversed.")
        reversal = cls._post_transaction(
            "reversal", f"reversal:{original.id}", reason, actor_id,
            {entry.account_id: -entry.amount_minor for entry in original.entries},
            reversal_of_id=original.id
        )

        from app.modules.commissions.earnings import reverse_collection
        reverse_collection(original, reversal)
        return reversal
