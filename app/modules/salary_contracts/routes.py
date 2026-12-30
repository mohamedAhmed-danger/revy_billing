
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

from app.modules.employees.service import EmployeeService

from app.modules.salary_contracts.enums import SalaryType
from app.extensions import db
from sqlalchemy.exc import OperationalError

from app.modules.salary_contracts.service import (
    SalaryContractService
)


salary_contracts_bp = Blueprint(
    "salary_contracts",
    __name__,
    url_prefix="/salary-contracts"
)


@salary_contracts_bp.get("/employee/<int:employee_id>")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def index(employee_id):

    employee = EmployeeService.get_employee_by_id(
        employee_id
    )

    if not employee:
        abort(404)

    contracts = (
        SalaryContractService.get_employee_contracts(
            employee_id
        )
    )

    return render_template(
        "salary_contracts/index.html",
        employee=employee,
        contracts=contracts,
        salary_types=list(SalaryType)
    )


@salary_contracts_bp.post("/employee/<int:employee_id>")
@roles_required(UserRole.ADMIN)
def create(employee_id):

    try:

        SalaryContractService.create_contract(
            employee_id=employee_id,
            salary_type=request.form.get(
                "salary_type", ""
            ),
            base_salary=request.form.get(
                "base_salary", "0"
            ),
            effective_from=request.form.get(
                "effective_from", ""
            ),
            notes=request.form.get(
                "notes", ""
            ),
            created_by_user_id=current_user.id
        )

    except ValueError as error:

        db.session.rollback()

        flash(str(error), "error")

    except OperationalError:

        db.session.rollback()

        flash(
            "Database operation failed. Please retry.",
            "error"
        )

    else:

        flash(
            "Salary contract created successfully.",
            "success"
        )

    return redirect(
        url_for(
            "salary_contracts.index",
            employee_id=employee_id
        )
    )