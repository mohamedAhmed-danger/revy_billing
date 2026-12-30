
from datetime import datetime, timezone

from app.extensions import db
from app.core.money import format_money

from app.modules.salary_contracts.enums import SalaryType


class SalaryContract(db.Model):

    __tablename__ = "salary_contracts"

    __table_args__ = (

        db.UniqueConstraint(
            "employee_id",
            "effective_from",
            name="uq_salary_contract_employee_date"
        ),

        db.CheckConstraint(
            "base_salary_minor >= 0",
            name="salary_non_negative"
        ),

        db.CheckConstraint(
            """
            (
                salary_type = 'variable'
                AND base_salary_minor = 0
            )
            OR
            (
                salary_type IN ('fixed', 'hybrid')
                AND base_salary_minor > 0
            )
            """,
            name="salary_type_amount"
        ),

    )

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    employee_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "employees.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    salary_type = db.Column(
        db.Enum(
            SalaryType,
            values_callable=lambda obj: [
                item.value for item in obj
            ],
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            name="salary_type"
        ),
        nullable=False
    )

    base_salary_minor = db.Column(
        db.BigInteger,
        nullable=False,
        default=0
    )

    effective_from = db.Column(
        db.Date,
        nullable=False
    )

    notes = db.Column(
        db.Text,
        nullable=True
    )

    created_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    employee = db.relationship(
        "Employee",
        backref="salary_contracts"
    )

    created_by = db.relationship(
        "User"
    )

    @property
    def formatted_salary(self):

        return format_money(
            self.base_salary_minor
        )

    def __repr__(self):

        return (
            f"<SalaryContract "
            f"employee={self.employee_id} "
            f"effective_from={self.effective_from}>"
        )
