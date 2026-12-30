
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    abort
)

from flask_login import current_user

from app.core.permissions import roles_required

from app.modules.users.enums import UserRole

from app.modules.payroll.service import PayrollService
from app.modules.payroll.models import PayrollRecord
from app.modules.ledger.settlement import finalize, pay
from app.modules.treasury.service import TreasuryService
from uuid import uuid4

from app.modules.payroll.enums import AdjustmentType

from app.modules.payroll.adjustment_service import (
    PayrollAdjustmentService
)
from app.modules.payroll.advance_service import (
    SalaryAdvanceService
)
payroll_bp = Blueprint(
    "payroll",
    __name__,
    url_prefix="/payroll"
)


@payroll_bp.get("/")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def index():

    periods = PayrollService.get_periods()

    return render_template(
        "payroll/index.html",
        periods=periods
    )


@payroll_bp.post("/generate")
@roles_required(UserRole.ACCOUNTANT)
def generate():

    try:

        period = PayrollService.generate_month(
            month_value=request.form.get("month", ""),
            created_by_user_id=current_user.id
        )

    except ValueError as error:

        flash(str(error), "error")

        return redirect(
            url_for("payroll.index")
        )

    flash(
        "Payroll generated successfully.",
        "success"
    )

    return redirect(
        url_for(
            "payroll.detail",
            period_id=period.id
        )
    )


@payroll_bp.get("/<int:period_id>")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def detail(period_id):

    period = PayrollService.get_period(
        period_id
    )

    if not period:
        abort(404)

    records = PayrollService.get_records(
        period_id
    )

    total_base_salary = sum(
        record.base_salary_minor
        for record in records
    )
    total_net_salary = sum(
    record.net_salary_minor
    for record in records
    )
    return render_template(
        "payroll/detail.html",
        period=period,
        records=records,
        total_base_salary=total_base_salary,
        total_net_salary=total_net_salary
    )


@payroll_bp.get("/records/<int:record_id>")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def record_detail(record_id):

    record = PayrollAdjustmentService.get_record(
        record_id
    )

    if not record:
        abort(404)
    available_advances = [

        advance

        for advance in
        SalaryAdvanceService.get_available_advances(
            record.employee_id
        )

        if advance.issued_on.replace(day=1)
        <= record.period.month

    ]
    return render_template(
        "payroll/record_detail.html",
        record=record,
        adjustment_types=list(AdjustmentType),
        adjustment_reference=uuid4().hex,
        available_advances=available_advances,
        accounts=TreasuryService.get_accounts(),
        token=uuid4().hex,
        advance_reference=uuid4().hex
    )



@payroll_bp.post(
    "/records/<int:record_id>/adjustments"
)
@roles_required(UserRole.ACCOUNTANT)
def add_adjustment(record_id):

    try:

        PayrollAdjustmentService.add_adjustment(
            record_id=record_id,

            adjustment_type=request.form.get(
                "adjustment_type", ""
            ),

            amount=request.form.get(
                "amount", ""
            ),

            description=request.form.get(
                "description", ""
            ),

            request_reference=request.form.get(
                "request_reference", ""
            ),

            created_by_user_id=current_user.id
        )

    except ValueError as error:

        flash(str(error), "error")

    else:

        flash(
            "Adjustment added successfully.",
            "success"
        )

    return redirect(
        url_for(
            "payroll.record_detail",
            record_id=record_id
        )
    )



@payroll_bp.post(
    "/records/<int:record_id>/"
    "adjustments/<int:adjustment_id>/void"
)
@roles_required(UserRole.ACCOUNTANT)
def void_adjustment(record_id, adjustment_id):

    try:

        PayrollAdjustmentService.void_adjustment(
            record_id=record_id,
            adjustment_id=adjustment_id,
            reason=request.form.get("reason", ""),
            voided_by_user_id=current_user.id
        )

    except ValueError as error:

        flash(str(error), "error")

    else:

        flash(
            "Adjustment voided successfully.",
            "success"
        )

    return redirect(
        url_for(
            "payroll.record_detail",
            record_id=record_id
        )
    )


@payroll_bp.post("/<int:period_id>/finalize")
@roles_required(UserRole.ACCOUNTANT)
def finalize_period(period_id):
    try:
        finalize(period_id, current_user.id)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Payroll finalized.", "success")
    return redirect(url_for("payroll.detail", period_id=period_id))


@payroll_bp.post("/records/<int:record_id>/pay")
@roles_required(UserRole.ACCOUNTANT)
def payment(record_id):
    try:
        pay(PayrollRecord, record_id, request.form.get("account_id", type=int),
            request.form.get("amount", ""), request.form.get("request_reference", ""),
            current_user.id)
    except ValueError as error:
        flash(str(error), "error")
    else:
        flash("Salary payment recorded.", "success")
    return redirect(url_for("payroll.record_detail", record_id=record_id))
