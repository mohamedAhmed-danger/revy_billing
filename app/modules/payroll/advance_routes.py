
from uuid import uuid4

from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash
)

from flask_login import current_user

from app.core.permissions import roles_required

from app.modules.users.enums import UserRole

from app.modules.employees.service import EmployeeService

from app.modules.treasury.service import TreasuryService

from app.modules.payroll.advance_service import (
    SalaryAdvanceService
)


advances_bp = Blueprint(
    "advances",
    __name__,
    url_prefix="/advances"
)


@advances_bp.get("/")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def index():

    advances = SalaryAdvanceService.get_advances()

    employees = [

        employee

        for employee in EmployeeService.get_all_employees()

        if employee.is_active

    ]

    accounts = TreasuryService.get_accounts()

    return render_template(
        "payroll/advances.html",

        advances=advances,

        employees=employees,

        accounts=accounts,

        request_reference=uuid4().hex
    )


@advances_bp.post("/issue")
@roles_required(UserRole.ACCOUNTANT)
def issue():

    try:

        employee_id = int(
            request.form.get("employee_id", "")
        )

        account_id = int(
            request.form.get("account_id", "")
        )

        SalaryAdvanceService.issue_advance(
            employee_id=employee_id,

            account_id=account_id,

            amount=request.form.get("amount", ""),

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
            "Salary advance issued successfully.",
            "success"
        )

    return redirect(
        url_for("advances.index")
    )


@advances_bp.post("/records/<int:record_id>/allocate")
@roles_required(UserRole.ACCOUNTANT)
def allocate(record_id):

    try:

        advance_id = int(
            request.form.get("advance_id", "")
        )

        SalaryAdvanceService.allocate_advance(
            record_id=record_id,

            advance_id=advance_id,

            amount=request.form.get("amount", ""),

            request_reference=request.form.get(
                "request_reference", ""
            ),

            created_by_user_id=current_user.id
        )

    except ValueError as error:

        flash(str(error), "error")

    else:

        flash(
            "Advance allocated successfully.",
            "success"
        )

    return redirect(

        url_for(
            "payroll.record_detail",
            record_id=record_id
        )

    )


@advances_bp.post(
    "/records/<int:record_id>/"
    "allocations/<int:allocation_id>/void"
)
@roles_required(UserRole.ACCOUNTANT)
def void_allocation(record_id, allocation_id):

    try:

        SalaryAdvanceService.void_allocation(
            record_id=record_id,

            allocation_id=allocation_id,

            reason=request.form.get("reason", ""),

            voided_by_user_id=current_user.id
        )

    except ValueError as error:

        flash(str(error), "error")

    else:

        flash(
            "Advance allocation voided.",
            "success"
        )

    return redirect(
        url_for(
            "payroll.record_detail",
            record_id=record_id
        )
    )
