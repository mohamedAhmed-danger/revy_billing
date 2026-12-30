from datetime import date

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.money import to_minor_units
from app.extensions import db
from app.modules.employees.models import Employee
from app.modules.salary_contracts.enums import SalaryType
from app.modules.salary_contracts.models import SalaryContract


class SalaryContractService:

    @staticmethod
    def get_employee_contracts(employee_id: int):
        return db.session.scalars(
            select(SalaryContract)
            .where(SalaryContract.employee_id == employee_id)
            .order_by(SalaryContract.effective_from.desc())
        ).all()

    @staticmethod
    def get_contract_for_month(employee_id: int, month: date):
        month_start = month.replace(day=1)

        return db.session.scalar(
            select(SalaryContract)
            .where(
                SalaryContract.employee_id == employee_id,
                SalaryContract.effective_from <= month_start
            )
            .order_by(SalaryContract.effective_from.desc())
            .limit(1)
        )

    @classmethod
    def create_contract(
        cls,
        employee_id: int,
        salary_type: str,
        base_salary: str,
        effective_from: str,
        created_by_user_id: int,
        notes: str = ""
    ):
        db.session.execute(
            update(Employee)
            .where(Employee.id == employee_id)
            .values(is_active=Employee.is_active)
            .execution_options(synchronize_session=False)
        )

        employee = db.session.get(Employee, employee_id)

        if not employee:
            raise ValueError("Employee not found.")

        if not employee.is_active:
            raise ValueError("Employee is inactive.")

        try:
            contract_type = SalaryType(salary_type)
        except ValueError:
            raise ValueError("Invalid salary type.")

        amount_minor = to_minor_units(base_salary)

        if contract_type == SalaryType.VARIABLE:
            if amount_minor != 0:
                raise ValueError(
                    "Variable salary must have zero base salary."
                )
        elif amount_minor <= 0:
            raise ValueError("Base salary must be greater than zero.")

        try:
            start_date = date.fromisoformat(effective_from)
        except ValueError:
            raise ValueError("Invalid effective date.")

        if start_date.day != 1:
            raise ValueError(
                "Contract must start on the first day of a month."
            )

        from app.modules.payroll.models import PayrollPeriod, PayrollRecord

        existing_payroll = db.session.scalar(
            select(PayrollRecord.id)
            .join(PayrollPeriod, PayrollPeriod.id == PayrollRecord.period_id)
            .where(
                PayrollRecord.employee_id == employee_id,
                PayrollPeriod.month >= start_date
            )
            .limit(1)
        )

        if existing_payroll:
            raise ValueError(
                "Cannot create a salary contract that affects "
                "an existing payroll record."
            )

        if employee.hire_date:
            hire_month = employee.hire_date.replace(day=1)

            if start_date < hire_month:
                raise ValueError(
                    "Contract cannot start before the hire month."
                )

        existing_contract = db.session.scalar(
            select(SalaryContract).where(
                SalaryContract.employee_id == employee_id,
                SalaryContract.effective_from == start_date
            )
        )

        if existing_contract:
            raise ValueError("A contract already exists for this month.")

        contract = SalaryContract(
            employee_id=employee_id,
            salary_type=contract_type,
            base_salary_minor=amount_minor,
            effective_from=start_date,
            notes=notes.strip(),
            created_by_user_id=created_by_user_id
        )

        try:
            db.session.add(contract)
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("Duplicate or invalid salary contract.")
        except Exception:
            db.session.rollback()
            raise

        return contract