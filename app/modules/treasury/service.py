from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import joinedload
from uuid import UUID
from app.core.money import to_minor_units
from app.extensions import db
from app.modules.ledger.models import FinancialTransaction, LedgerEntry
from app.modules.ledger.service import LedgerService
from app.modules.treasury.enums import TreasuryAccountType
from app.modules.treasury.models import TreasuryAccount


class TreasuryService:

    @staticmethod
    def get_account(account_id: int):
        return db.session.get(TreasuryAccount, account_id)

    @staticmethod
    def get_balance(account_id: int):
        return LedgerService.get_balance(account_id)

    @staticmethod
    def get_accounts():
        balances = (
            select(
                LedgerEntry.account_id,
                func.sum(LedgerEntry.amount_minor).label("balance")
            )
            .group_by(LedgerEntry.account_id)
            .subquery()
        )

        statement = (
            select(
                TreasuryAccount,
                func.coalesce(balances.c.balance, 0).label("balance_minor")
            )
            .outerjoin(
                balances,
                balances.c.account_id == TreasuryAccount.id
            )
            .order_by(TreasuryAccount.id)
        )

        return db.session.execute(statement).all()

    @staticmethod
    def get_account_history(account_id: int):
        return db.session.scalars(
            select(LedgerEntry)
            .join(LedgerEntry.transaction)
            .options(
                joinedload(LedgerEntry.transaction)
                .joinedload(FinancialTransaction.created_by)
            )
            .where(LedgerEntry.account_id == account_id)
            .order_by(
                FinancialTransaction.occurred_on.desc(),
                LedgerEntry.id.desc()
            )
        ).all()

    @classmethod
    def create_account(
        cls,
        name: str,
        account_type: str,
        opening_balance: str,
        created_by_user_id: int
    ):
        name = name.strip()

        if not name or len(name) > 120:
            raise ValueError("Invalid account name.")

        if account_type == "instapay":
            raise ValueError("Use InstaPay as a bank collection channel.")
        try:
            treasury_type = TreasuryAccountType("bank" if account_type == "collection" else account_type)
        except ValueError:
            raise ValueError("Invalid account type.")

        opening_amount = to_minor_units(opening_balance)

        account = TreasuryAccount(
            name=name,
            account_type=treasury_type,
            is_collection=account_type == "collection",
            created_by_user_id=created_by_user_id,
            is_active=True
        )

        try:
            db.session.add(account)
            db.session.flush()

            from app.modules.projects.models import Audit
            db.session.add(Audit(created_by_user_id=created_by_user_id, event="Account created",
                                 after=dict(account_id=account.id, kind=account.kind, name=name,
                                            opening_minor=opening_amount)))

            if opening_amount > 0:
                LedgerService.record_opening_balance(
                    account_id=account.id,
                    amount_minor=opening_amount,
                    description=f"Opening balance - {account.name}",
                    created_by_user_id=created_by_user_id
                )

            db.session.commit()

        except IntegrityError:
            db.session.rollback()
            raise ValueError("Duplicate or invalid treasury account.")

        except OperationalError:
            db.session.rollback()
            raise ValueError("Database operation failed. Please retry.")

        except Exception:
            db.session.rollback()
            raise

        return account


        
    @staticmethod
    def transfer_funds(
        from_account_id: str,
        to_account_id: str,
        amount: str,
        request_reference: str,
        description: str,
        created_by_user_id: int
    ):

        try:

            source_id = int(from_account_id)
            destination_id = int(to_account_id)

            transfer_id = UUID(request_reference).hex

        except (ValueError, TypeError):
            raise ValueError("Invalid transfer data.")

        amount_minor = to_minor_units(amount)

        reference = f"transfer:{transfer_id}"

        description = description.strip()

        if not description:
            description = "Internal treasury transfer"

        try:

            transaction = LedgerService.transfer(
                from_account_id=source_id,
                to_account_id=destination_id,
                amount_minor=amount_minor,
                reference=reference,
                description=description,
                created_by_user_id=created_by_user_id
            )

            db.session.commit()

        except IntegrityError:

            db.session.rollback()

            raise ValueError(
                "Duplicate or invalid transaction."
            )

        except OperationalError:

            db.session.rollback()

            raise ValueError(
                "Database operation failed. Please retry."
            )

        except Exception:

            db.session.rollback()
            raise

        return transaction
