
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select, update

from sqlalchemy.orm import (
    joinedload,
    selectinload
)

from sqlalchemy.exc import (
    IntegrityError,
    OperationalError
)

from app.extensions import db

from app.core.money import to_minor_units

from app.modules.payroll.enums import AdjustmentType

from app.modules.payroll.models import (
    PayrollPeriod,
    PayrollRecord,
    PayrollAdjustment
)


class PayrollAdjustmentService:

    @staticmethod
    def get_record(record_id: int):

        return db.session.scalar(

            select(PayrollRecord)

            .options(
                joinedload(PayrollRecord.employee),
                joinedload(PayrollRecord.period),
                selectinload(PayrollRecord.adjustments),
                selectinload(PayrollRecord.advance_allocations)
            )

            .where(
                PayrollRecord.id == record_id
            )

            .execution_options(
                populate_existing=True
            )

        )

    @classmethod
    def _lock_draft_record(cls, record_id: int):

        period_id = (
            select(PayrollRecord.period_id)
            .where(
                PayrollRecord.id == record_id
            )
            .scalar_subquery()
        )

        db.session.execute(

            update(PayrollPeriod)

            .where(PayrollPeriod.id == period_id)

            .values(
                status=PayrollPeriod.status
            )

            .execution_options(
                synchronize_session=False
            )

        )

        record = cls.get_record(record_id)

        if not record:
            raise ValueError(
                "Payroll record not found."
            )

        if record.period.status != "draft":
            raise ValueError(
                "Only draft payroll can be modified."
            )

        return record

    @classmethod
    def add_adjustment(
        cls,
        record_id: int,
        adjustment_type: str,
        amount: str,
        description: str,
        request_reference: str,
        created_by_user_id: int
    ):

        try:
            kind = AdjustmentType(adjustment_type)

        except ValueError:
            raise ValueError(
                "Invalid adjustment type."
            )

        amount_minor = to_minor_units(amount)

        if amount_minor <= 0:
            raise ValueError(
                "Amount must be greater than zero."
            )

        description = description.strip()

        if not description or len(description) > 255:
            raise ValueError(
                "Invalid adjustment description."
            )

        try:
            reference = UUID(request_reference).hex

        except (ValueError, TypeError):
            raise ValueError("Invalid reference.")

        try:

            record = cls._lock_draft_record(
                record_id
            )

            existing = db.session.scalar(

                select(PayrollAdjustment.id)

                .where(
                    PayrollAdjustment.reference == reference
                )

            )

            if existing:
                raise ValueError(
                    "Adjustment already recorded."
                )

            if kind == AdjustmentType.VARIABLE_PAY:

                if record.salary_type not in (
                    "variable",
                    "hybrid"
                ):
                    raise ValueError(
                        "Variable pay is not allowed "
                        "for this salary type."
                    )

            if kind == AdjustmentType.DEDUCTION:

                if amount_minor > record.net_salary_minor:

                    raise ValueError(
                        "Deduction exceeds net salary."
                    )

            adjustment = PayrollAdjustment(
                payroll_record_id=record.id,
                adjustment_type=kind.value,
                amount_minor=amount_minor,
                reference=reference,
                description=description,
                created_by_user_id=created_by_user_id
            )

            db.session.add(adjustment)
            db.session.commit()

        except IntegrityError:

            db.session.rollback()

            raise ValueError(
                "Duplicate or invalid adjustment."
            )

        except OperationalError:

            db.session.rollback()

            raise ValueError(
                "Database operation failed. Please retry."
            )

        except Exception:

            db.session.rollback()
            raise

        return adjustment

    @classmethod
    def void_adjustment(
        cls,
        record_id: int,
        adjustment_id: int,
        reason: str,
        voided_by_user_id: int
    ):

        reason = reason.strip()

        if not reason or len(reason) > 255:
            raise ValueError(
                "A valid cancellation reason is required."
            )

        try:

            record = cls._lock_draft_record(
                record_id
            )

            adjustment = db.session.scalar(

                select(PayrollAdjustment)

                .where(
                    PayrollAdjustment.id == adjustment_id,
                    PayrollAdjustment.payroll_record_id == record_id
                )

            )

            if not adjustment:
                raise ValueError(
                    "Adjustment not found."
                )

            if adjustment.is_voided:
                raise ValueError(
                    "Adjustment is already voided."
                )

            new_net_salary = (

                record.net_salary_minor

                - adjustment.signed_amount_minor

            )

            if new_net_salary < 0:
                raise ValueError(
                    "Voiding this adjustment would "
                    "make the net salary negative."
                )

            adjustment.voided_at = datetime.now(
                timezone.utc
            )

            adjustment.voided_by_user_id = (
                voided_by_user_id
            )

            adjustment.void_reason = reason

            db.session.commit()

        except OperationalError:

            db.session.rollback()

            raise ValueError(
                "Database operation failed. Please retry."
            )

        except Exception:

            db.session.rollback()
            raise

        return adjustment
