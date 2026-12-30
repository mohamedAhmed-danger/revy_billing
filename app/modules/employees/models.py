from datetime import datetime, timezone

from app.extensions import db


class Employee(db.Model):

    __tablename__ = "employees"

    __table_args__ = (
        db.CheckConstraint(
            "commission_rate_bps >= 0 "
            "AND commission_rate_bps <= 10000",
            name="commission_rate_range"
        ),
    )

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    user_id = db.Column(
        db.Integer,
        db.ForeignKey("users.id"),
        nullable=True,
        unique=True
    )

    employee_code = db.Column(
        db.String(30),
        unique=True,
        nullable=False
    )

    full_name = db.Column(
        db.String(150),
        nullable=False
    )

    position = db.Column(
        db.String(100),
        nullable=False
    )

    phone = db.Column(
        db.String(30),
        nullable=True
    )

    hire_date = db.Column(
        db.Date,
        nullable=False
    )

    commission_rate_bps = db.Column(
        db.Integer,
        nullable=False,
        default=0
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )

    user = db.relationship(
        "User",
        back_populates="employee"
    )

    def __repr__(self):
        return f"<Employee {self.employee_code}>"