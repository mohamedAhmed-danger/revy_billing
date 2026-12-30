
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

from app.modules.employees.models import Employee

from app.modules.ledger.service import LedgerService

from app.modules.payroll.adjustment_service import (
    PayrollAdjustmentService
)

from app.modules.payroll.models import (
    PayrollRecord,
    SalaryAdvance,
    SalaryAdvanceAllocation
)


class SalaryAdvanceService:

    @staticmethod
    def get_advances(employee_id=None):

        statement = (

            select(SalaryAdvance)

            .options(

                joinedload(SalaryAdvance.employee),

                joinedload(SalaryAdvance.account),

                selectinload(SalaryAdvance.allocations)
                .joinedload(
                    SalaryAdvanceAllocation.payroll_record
                )
                .joinedload(
                    PayrollRecord.period
                )

            )

            .order_by(SalaryAdvance.id.desc())

        )

        if employee_id is not None:

            statement = statement.where(
                SalaryAdvance.employee_id == employee_id
            )

        return db.session.scalars(statement).all()

    @classmethod
    def get_available_advances(cls, employee_id):

        return [

            advance

            for advance in cls.get_advances(employee_id)

            if advance.available_minor > 0

        ]

    @staticmethod
    def issue_advance(
        employee_id: int,
        account_id: int,
        amount: str,
        description: str,
        request_reference: str,
        created_by_user_id: int
    ):

        amount_minor = to_minor_units(amount)

        LedgerService.validate_amount(amount_minor)

        description = description.strip()

        if not description or len(description) > 255:
            raise ValueError("Invalid advance description.")

        try:
            reference = UUID(request_reference).hex

        except (ValueError, TypeError):
            raise ValueError("Invalid request reference.")

        try:

            db.session.execute(

                update(Employee)

                .where(Employee.id == employee_id)

                .values(
                    is_active=Employee.is_active
                )

                .execution_options(
                    synchronize_session=False
                )

            )

            employee = db.session.get(
                Employee,
                employee_id,
                populate_existing=True
            )

            if not employee:
                raise ValueError("Employee not found.")

            if not employee.is_active:
                raise ValueError("Employee is inactive.")

            transaction = LedgerService.record_expense(
                account_id=account_id,

                amount_minor=amount_minor,

                transaction_type="salary_advance",

                reference=f"advance:{reference}",

                description=description,

                created_by_user_id=created_by_user_id
            )

            advance = SalaryAdvance(
                employee_id=employee.id,

                account_id=account_id,

                financial_transaction_id=transaction.id,

                amount_minor=amount_minor,

                description=description,

                issued_on=transaction.occurred_on,

                created_by_user_id=created_by_user_id
            )

            db.session.add(advance)
            db.session.commit()

        except IntegrityError:

            db.session.rollback()

            raise ValueError(
                "Duplicate or invalid salary advance."
            )

        except OperationalError:

            db.session.rollback()

            raise ValueError(
                "Database operation failed. Please retry."
            )

        except Exception:

            db.session.rollback()
            raise

        return advance

    @classmethod
    def allocate_advance(
        cls,
        record_id: int,
        advance_id: int,
        amount: str,
        request_reference: str,
        created_by_user_id: int
    ):

        amount_minor = to_minor_units(amount)

        LedgerService.validate_amount(amount_minor)

        try:
            reference = UUID(request_reference).hex

        except (ValueError, TypeError):
            raise ValueError("Invalid request reference.")

        try:

            record = (
                PayrollAdjustmentService._lock_draft_record(
                    record_id
                )
            )

            advance = db.session.get(
                SalaryAdvance,
                advance_id
            )

            if not advance:
                raise ValueError("Salary advance not found.")

            if advance.employee_id != record.employee_id:

                raise ValueError(
                    "Advance belongs to another employee."
                )

            if record.period.month < (
                advance.issued_on.replace(day=1)
            ):

                raise ValueError(
                    "Cannot allocate an advance to a month "
                    "before it was issued."
                )

            existing = db.session.scalar(

                select(SalaryAdvanceAllocation.id)

                .where(
                    SalaryAdvanceAllocation.reference == reference
                )

            )

            if existing:

                raise ValueError(
                    "Allocation already recorded."
                )

            if amount_minor > advance.available_minor:

                raise ValueError(
                    "Amount exceeds available advance balance."
                )

            if amount_minor > record.net_salary_minor:

                raise ValueError(
                    "Amount exceeds net salary."
                )

            allocation = SalaryAdvanceAllocation(
                advance_id=advance.id,

                payroll_record_id=record.id,

                amount_minor=amount_minor,

                reference=reference,

                created_by_user_id=created_by_user_id
            )

            db.session.add(allocation)
            db.session.commit()

        except IntegrityError:

            db.session.rollback()

            raise ValueError(
                "Duplicate or invalid advance allocation."
            )

        except OperationalError:

            db.session.rollback()

            raise ValueError(
                "Database operation failed. Please retry."
            )

        except Exception:

            db.session.rollback()
            raise

        return allocation

    @staticmethod
    def void_allocation(
        record_id: int,
        allocation_id: int,
        reason: str,
        voided_by_user_id: int
    ):

        reason = reason.strip()

        if not reason or len(reason) > 255:
            raise ValueError("Invalid cancellation reason.")

        try:

            PayrollAdjustmentService._lock_draft_record(
                record_id
            )

            allocation = db.session.scalar(

                select(SalaryAdvanceAllocation)

                .where(
                    SalaryAdvanceAllocation.id == allocation_id,

                    SalaryAdvanceAllocation.payroll_record_id
                    == record_id
                )

            )

            if not allocation:
                raise ValueError("Allocation not found.")

            if allocation.is_voided:
                raise ValueError("Allocation already voided.")

            allocation.voided_at = datetime.now(
                timezone.utc
            )

            allocation.voided_by_user_id = voided_by_user_id

            allocation.void_reason = reason

            db.session.commit()

        except OperationalError:

            db.session.rollback()

            raise ValueError(
                "Database operation failed. Please retry."
            )

        except Exception:

            db.session.rollback()
            raise

        return allocation
