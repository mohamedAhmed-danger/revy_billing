
from datetime import date
from decimal import Decimal, InvalidOperation

from sqlalchemy import select, or_, update
from sqlalchemy.orm import joinedload
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.modules.employees.models import Employee
from app.modules.users.models import User


from app.modules.projects.models import Audit


def employee_snapshot(employee):
    return dict(employee_id=employee.id, code=employee.employee_code, name=employee.full_name,
                user_id=employee.user_id, position=employee.position, hire_date=str(employee.hire_date),
                commission_rate_bps=employee.commission_rate_bps, active=employee.is_active)


class EmployeeService:

    @staticmethod
    def get_all_employees():

        return db.session.scalars(
            select(Employee)
            .options(joinedload(Employee.user))
            .order_by(Employee.id.desc())
        ).all()

    @staticmethod
    def get_employee_by_id(employee_id: int):

        return db.session.get(Employee, employee_id)

    @staticmethod
    def get_available_users(employee_id=None):

        statement = (
            select(User)
            .outerjoin(
                Employee,
                Employee.user_id == User.id
            )
            .where(
                or_(
                    Employee.id.is_(None),
                    Employee.id == employee_id
                )
            )
            .order_by(User.full_name)
        )

        return db.session.scalars(statement).all()

    @staticmethod
    def parse_commission_rate(value: str):

        try:
            rate = Decimal(value)

        except (InvalidOperation, ValueError):
            raise ValueError("Invalid commission rate.")

        if not rate.is_finite() or not 0 <= rate <= 100:
            raise ValueError(
                "Commission rate must be between 0 and 100."
            )

        basis_points = rate * 100

        if basis_points != basis_points.to_integral_value():
            raise ValueError(
                "Commission rate supports up to 2 decimal places."
            )

        return int(basis_points)

    @classmethod
    def save_employee(
        cls,
        data,
        actor_id,
        employee_id=None
    ):

        employee_code = data.get(
            "employee_code", ""
        ).strip().upper()

        full_name = data.get(
            "full_name", ""
        ).strip()

        position = data.get(
            "position", ""
        ).strip()

        phone = data.get(
            "phone", ""
        ).strip()

        if not employee_code:
            raise ValueError("Employee code is required.")

        if not full_name:
            raise ValueError("Full name is required.")

        if not position:
            raise ValueError("Position is required.")

        try:
            hire_date = date.fromisoformat(
                data.get("hire_date", "")
            )

        except ValueError:
            raise ValueError("Invalid hire date.")

        commission_rate_bps = cls.parse_commission_rate(
            data.get("commission_rate", "0")
        )

        status = data.get("status", "active")

        if status not in ("active", "inactive"):
            raise ValueError("Invalid employee status.")

        user_id = None

        raw_user_id = data.get("user_id", "").strip()

        if raw_user_id:

            try:
                user_id = int(raw_user_id)

            except ValueError:
                raise ValueError("Invalid user account.")

            user = db.session.get(User, user_id)

            if not user:
                raise ValueError("User account not found.")

            linked_employee = db.session.scalar(
                select(Employee).where(
                    Employee.user_id == user_id
                )
            )

            if (
                linked_employee
                and linked_employee.id != employee_id
            ):
                raise ValueError(
                    "User is already linked to another employee."
                )

        existing_employee = db.session.scalar(
            select(Employee).where(
                Employee.employee_code == employee_code
            )
        )

        if (
            existing_employee
            and existing_employee.id != employee_id
        ):
            raise ValueError("Employee code already exists.")

        if employee_id is not None:

            db.session.execute(update(Employee).where(Employee.id == employee_id)
                               .values(id=Employee.id).execution_options(synchronize_session=False))
            employee = db.session.get(Employee, employee_id, populate_existing=True)

            if not employee:
                raise ValueError("Employee not found.")

        else:

            employee = Employee()

        before = employee_snapshot(employee) if employee_id else None
        employee.employee_code = employee_code
        employee.full_name = full_name
        employee.position = position
        employee.phone = phone
        employee.hire_date = hire_date
        employee.commission_rate_bps = commission_rate_bps
        employee.user_id = user_id
        employee.is_active = status == "active"

        try:

            db.session.add(employee)
            db.session.flush()
            db.session.add(Audit(created_by_user_id=actor_id, event="Employee saved",
                                 before=before, after=employee_snapshot(employee)))
            db.session.commit()

        except IntegrityError:
            db.session.rollback()

            raise ValueError(
                "Duplicate or invalid employee data."
            )

        except Exception:
            db.session.rollback()
            raise

        return employee
