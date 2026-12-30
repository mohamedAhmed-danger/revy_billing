
from datetime import datetime, timezone

from app.extensions import db
from app.modules.ledger.payments import Payable


class PayrollPeriod(db.Model):

    __tablename__ = "payroll_periods"

    __table_args__ = (

        db.CheckConstraint(
            "status IN ('draft', 'finalized', 'closed')",
            name="valid_status"
        ),

    )

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    month = db.Column(
        db.Date,
        unique=True,
        nullable=False
    )

    status = db.Column(
        db.String(20),
        nullable=False,
        default="draft"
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

    records = db.relationship(
        "PayrollRecord",
        back_populates="period"
    )


    finalized_at = db.Column(db.DateTime)
    finalized_by_user_id = db.Column(db.ForeignKey("users.id"))


class PayrollRecord(Payable, db.Model):
    finalized_net_minor = db.Column(db.BigInteger)
    payments = db.relationship("Payment", order_by="Payment.entry_id")

    @property
    def outstanding_minor(self):
        return self.net_salary_minor - self.paid_minor


    __tablename__ = "payroll_records"

    __table_args__ = (

        db.UniqueConstraint(
            "period_id",
            "employee_id",
            name="uq_payroll_period_employee"
        ),

        db.CheckConstraint(
            "contract_base_minor >= 0",
            name="non_negative_contract_base"
        ),

        db.CheckConstraint(
            "base_salary_minor >= 0",
            name="non_negative_base_salary"
        ),

        db.CheckConstraint(
            """
            calendar_days BETWEEN 28 AND 31
            AND eligible_days BETWEEN 1 AND calendar_days
            """,
            name="valid_payroll_days"
        ),

        db.CheckConstraint(
            "salary_type IN ('fixed', 'variable', 'hybrid')",
            name="valid_salary_type"
        ),

    )

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    period_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "payroll_periods.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    employee_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "employees.id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        index=True
    )

    salary_contract_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "salary_contracts.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    salary_type = db.Column(
        db.String(20),
        nullable=False
    )

    contract_base_minor = db.Column(
        db.BigInteger,
        nullable=False
    )

    base_salary_minor = db.Column(
        db.BigInteger,
        nullable=False
    )

    eligible_days = db.Column(
        db.Integer,
        nullable=False
    )

    calendar_days = db.Column(
        db.Integer,
        nullable=False
    )

    hire_date_snapshot = db.Column(
        db.Date,
        nullable=False
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    employee = db.relationship("Employee")

    salary_contract = db.relationship(
        "SalaryContract"
    )

    period = db.relationship(
        "PayrollPeriod",
        back_populates="records"
    )


    
    adjustments = db.relationship(
        "PayrollAdjustment",
        back_populates="payroll_record"
    )


    @property
    def total_additions_minor(self):

        return sum(
            adjustment.amount_minor
            for adjustment in self.adjustments

            if not adjustment.is_voided

            and adjustment.adjustment_type != "deduction"
        )


    @property
    def total_deductions_minor(self):

        return sum(
            adjustment.amount_minor
            for adjustment in self.adjustments

            if not adjustment.is_voided

            and adjustment.adjustment_type == "deduction"
        )


    @property
    def gross_salary_minor(self):

        return (
            self.base_salary_minor
            + self.total_additions_minor
        )


    @property
    def net_salary_minor(self):
        if self.finalized_net_minor is not None:
            return self.finalized_net_minor

        return (

            self.gross_salary_minor

            - self.total_deductions_minor

            - self.total_advance_deductions_minor

        )
    advance_allocations = db.relationship(
    "SalaryAdvanceAllocation",
    back_populates="payroll_record"
    )


    @property
    def total_advance_deductions_minor(self):

        return sum(
            allocation.amount_minor

            for allocation in self.advance_allocations

            if not allocation.is_voided
        )

class PayrollAdjustment(db.Model):

    __tablename__ = "payroll_adjustments"

    __table_args__ = (

        db.CheckConstraint(
            "amount_minor > 0",
            name="positive_amount"
        ),

        db.CheckConstraint(
            """
            adjustment_type IN (
                'variable_pay',
                'bonus',
                'allowance',
                'overtime',
                'deduction'
            )
            """,
            name="valid_adjustment_type"
        ),

    )

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    payroll_record_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "payroll_records.id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        index=True
    )

    adjustment_type = db.Column(
        db.String(30),
        nullable=False
    )

    amount_minor = db.Column(
        db.BigInteger,
        nullable=False
    )

    reference = db.Column(
        db.String(32),
        nullable=False,
        unique=True
    )

    description = db.Column(
        db.String(255),
        nullable=False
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

    voided_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    voided_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT"
        ),
        nullable=True
    )

    void_reason = db.Column(
        db.String(255),
        nullable=True
    )

    payroll_record = db.relationship(
        "PayrollRecord",
        back_populates="adjustments"
    )

    @property
    def is_voided(self):

        return self.voided_at is not None

    @property
    def signed_amount_minor(self):

        if self.adjustment_type == "deduction":
            return -self.amount_minor

        return self.amount_minor



class SalaryAdvance(db.Model):

    __tablename__ = "salary_advances"

    __table_args__ = (

        db.CheckConstraint(
            "amount_minor > 0",
            name="positive_amount"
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
        nullable=False,
        index=True
    )

    account_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "treasury_accounts.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    financial_transaction_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "financial_transactions.id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        unique=True
    )

    amount_minor = db.Column(
        db.BigInteger,
        nullable=False
    )

    description = db.Column(
        db.String(255),
        nullable=False
    )

    issued_on = db.Column(
        db.Date,
        nullable=False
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

    employee = db.relationship("Employee")

    account = db.relationship("TreasuryAccount")

    financial_transaction = db.relationship(
        "FinancialTransaction"
    )

    allocations = db.relationship(
        "SalaryAdvanceAllocation",
        back_populates="advance"
    )

    @property
    def allocated_minor(self):

        return sum(
            allocation.amount_minor
            for allocation in self.allocations
            if not allocation.is_voided
        )

    @property
    def settled_minor(self):

        return sum(
            allocation.amount_minor
            for allocation in self.allocations

            if not allocation.is_voided

            and allocation.payroll_record.period.status
            in ("finalized", "closed")
        )

    @property
    def reserved_minor(self):

        return (
            self.allocated_minor
            - self.settled_minor
        )

    @property
    def outstanding_minor(self):

        return (
            self.amount_minor
            - self.settled_minor
        )

    @property
    def available_minor(self):

        return (
            self.amount_minor
            - self.allocated_minor
        )




class SalaryAdvanceAllocation(db.Model):

    __tablename__ = "salary_advance_allocations"

    __table_args__ = (

        db.CheckConstraint(
            "amount_minor > 0",
            name="positive_amount"
        ),

    )

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    advance_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "salary_advances.id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        index=True
    )

    payroll_record_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "payroll_records.id",
            ondelete="RESTRICT"
        ),
        nullable=False,
        index=True
    )

    amount_minor = db.Column(
        db.BigInteger,
        nullable=False
    )

    reference = db.Column(
        db.String(32),
        nullable=False,
        unique=True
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

    voided_at = db.Column(
        db.DateTime(timezone=True),
        nullable=True
    )

    voided_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT"
        ),
        nullable=True
    )

    void_reason = db.Column(
        db.String(255),
        nullable=True
    )

    advance = db.relationship(
        "SalaryAdvance",
        back_populates="allocations"
    )

    payroll_record = db.relationship(
        "PayrollRecord",
        back_populates="advance_allocations"
    )

    @property
    def is_voided(self):

        return self.voided_at is not None

