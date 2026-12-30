
import calendar

from datetime import date
from decimal import Decimal, ROUND_HALF_UP

from sqlalchemy import select, update
from sqlalchemy.orm import joinedload,selectinload

from sqlalchemy.exc import (
    IntegrityError,
    OperationalError
)

from app.extensions import db

from app.modules.employees.models import Employee

from app.modules.salary_contracts.service import (
    SalaryContractService
)

from app.modules.payroll.models import (
    PayrollPeriod,
    PayrollRecord
)


class PayrollService:

    @staticmethod
    def get_periods():

        return db.session.scalars(

            select(PayrollPeriod)
            .order_by(PayrollPeriod.month.desc())

        ).all()

    @staticmethod
    def get_period(period_id: int):

        return db.session.get(
            PayrollPeriod,
            period_id
        )

    @staticmethod
    def get_records(period_id: int):

        return db.session.scalars(

            select(PayrollRecord)

            .options(
                joinedload(PayrollRecord.employee),
                selectinload(PayrollRecord.adjustments),
                 selectinload(PayrollRecord.advance_allocations)
                
            )

            .where(
                PayrollRecord.period_id == period_id
            )

            .order_by(PayrollRecord.employee_id)

        ).all()

    @staticmethod
    def calculate_eligible_days(
        hire_date: date,
        month: date
    ):

        month_start = month.replace(day=1)

        calendar_days = calendar.monthrange(
            month.year,
            month.month
        )[1]

        month_end = month.replace(
            day=calendar_days
        )

        if hire_date > month_end:
            return 0, calendar_days

        eligible_start = max(
            hire_date,
            month_start
        )

        eligible_days = (
            month_end - eligible_start
        ).days + 1

        return eligible_days, calendar_days

    @staticmethod
    def calculate_prorated_salary(
        base_salary_minor: int,
        eligible_days: int,
        calendar_days: int
    ):

        amount = (

            Decimal(base_salary_minor)
            * Decimal(eligible_days)
            / Decimal(calendar_days)

        )

        return int(
            amount.quantize(
                Decimal("1"),
                rounding=ROUND_HALF_UP
            )
        )

    @classmethod
    def generate_month(
        cls,
        month_value: str,
        created_by_user_id: int
    ):

        try:

            month = date.fromisoformat(
                f"{month_value}-01"
            )

        except ValueError:
            raise ValueError(
                "Invalid payroll month."
            )

        if month > date.today().replace(day=1):
            raise ValueError(
                "Cannot generate payroll for a future month."
            )

        try:

            # Acquire SQLite write lock before generating payroll.

            db.session.execute(

                update(Employee)

                .where(Employee.is_active.is_(True))

                .values(
                    is_active=Employee.is_active
                )

                .execution_options(
                    synchronize_session=False
                )

            )

            period = db.session.scalar(

                select(PayrollPeriod)
                .where(PayrollPeriod.month == month)

            )

            if period is None:

                period = PayrollPeriod(
                    month=month,
                    status="draft",
                    created_by_user_id=created_by_user_id
                )

                db.session.add(period)
                db.session.flush()

            elif period.status != "draft":

                raise ValueError(
                    "Payroll period is no longer editable."
                )

            existing_employee_ids = set(

                db.session.scalars(

                    select(PayrollRecord.employee_id)

                    .where(
                        PayrollRecord.period_id == period.id
                    )

                ).all()

            )

            employees = db.session.scalars(

                select(Employee)

                .where(
                    Employee.is_active.is_(True)
                )

                .order_by(Employee.id)

            ).all()

            missing_contracts = []

            for employee in employees:

                if employee.id in existing_employee_ids:
                    continue

                if not employee.hire_date:
                    raise ValueError(
                        f"Missing hire date: {employee.employee_code}"
                    )

                eligible_days, calendar_days = (
                    cls.calculate_eligible_days(
                        hire_date=employee.hire_date,
                        month=month
                    )
                )

                if eligible_days == 0:
                    continue

                contract = (
                    SalaryContractService.get_contract_for_month(
                        employee_id=employee.id,
                        month=month
                    )
                )

                if not contract:

                    missing_contracts.append(
                        employee.employee_code
                    )

                    continue

                prorated_salary = (
                    cls.calculate_prorated_salary(
                        base_salary_minor=contract.base_salary_minor,
                        eligible_days=eligible_days,
                        calendar_days=calendar_days
                    )
                )

                record = PayrollRecord(
                    period_id=period.id,
                    employee_id=employee.id,
                    salary_contract_id=contract.id,
                    salary_type=contract.salary_type.value,
                    contract_base_minor=contract.base_salary_minor,
                    base_salary_minor=prorated_salary,
                    eligible_days=eligible_days,
                    calendar_days=calendar_days,
                    hire_date_snapshot=employee.hire_date
                )

                db.session.add(record)

            if missing_contracts:

                codes = ", ".join(missing_contracts)

                raise ValueError(
                    f"Missing salary contracts: {codes}"
                )

            db.session.commit()

        except IntegrityError:

            db.session.rollback()

            raise ValueError(
                "Duplicate or invalid payroll data."
            )

        except OperationalError:

            db.session.rollback()

            raise ValueError(
                "Database operation failed. Please retry."
            )

        except Exception:

            db.session.rollback()
            raise

        return period
