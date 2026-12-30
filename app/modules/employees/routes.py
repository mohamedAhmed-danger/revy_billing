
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


employees_bp = Blueprint(
    "employees",
    __name__,
    url_prefix="/employees"
)


@employees_bp.get("/")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def index():

    employees = EmployeeService.get_all_employees()

    return render_template(
        "employees/index.html",
        employees=employees
    )


@employees_bp.route("/create", methods=["GET", "POST"])
@roles_required(UserRole.ADMIN)
def create():

    if request.method == "POST":

        try:

            EmployeeService.save_employee(
                actor_id=current_user.id,
                data=request.form
            )

        except ValueError as error:

            flash(str(error), "error")

            return render_template(
                "employees/form.html",
                employee=None,
                users=EmployeeService.get_available_users()
            ), 400

        flash(
            "Employee created successfully.",
            "success"
        )

        return redirect(
            url_for("employees.index")
        )

    return render_template(
        "employees/form.html",
        employee=None,
        users=EmployeeService.get_available_users()
    )


@employees_bp.route(
    "/<int:employee_id>/edit",
    methods=["GET", "POST"]
)
@roles_required(UserRole.ADMIN)
def edit(employee_id):

    employee = EmployeeService.get_employee_by_id(
        employee_id
    )

    if not employee:
        abort(404)

    if request.method == "POST":

        try:

            EmployeeService.save_employee(
                actor_id=current_user.id,
                data=request.form,
                employee_id=employee_id
            )

        except ValueError as error:

            flash(str(error), "error")

            return render_template(
                "employees/form.html",
                employee=employee,
                users=EmployeeService.get_available_users(
                    employee_id
                )
            ), 400

        flash(
            "Employee updated successfully.",
            "success"
        )

        return redirect(
            url_for("employees.index")
        )

    return render_template(
        "employees/form.html",
        employee=employee,
        users=EmployeeService.get_available_users(
            employee_id
        )
    )
