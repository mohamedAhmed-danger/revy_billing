
from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash
)

from app.core.permissions import roles_required
from app.modules.users.enums import UserRole
from app.modules.users.service import UserService
from flask import abort
from flask_login import current_user


users_bp = Blueprint(
    "users",
    __name__,
    url_prefix="/users"
)


@users_bp.get("/")
@roles_required(UserRole.ADMIN)
def index():

    users = UserService.get_all_users()

    return render_template(
        "users/index.html",
        users=users
    )


@users_bp.route("/create", methods=["GET", "POST"])
@roles_required(UserRole.ADMIN)
def create():

    if request.method == "POST":

        full_name = request.form.get("full_name", "")
        email = request.form.get("email", "")
        password = request.form.get("password", "")
        role = request.form.get("role", "")

        try:

            UserService.create_user(
                actor_id=current_user.id,
                full_name=full_name,
                email=email,
                password=password,
                role=role
            )

        except ValueError as error:

            flash(str(error), "error")

            return render_template(
                "users/create.html",
                roles=list(UserRole)
            ), 400

        flash("User created successfully.", "success")

        return redirect(url_for("users.index"))

    return render_template(
        "users/create.html",
        roles=list(UserRole)
    )


@users_bp.route(
    "/<int:user_id>/edit",
    methods=["GET", "POST"]
)
@roles_required(UserRole.ADMIN)
def edit(user_id):

    user = UserService.get_user_by_id(user_id)

    if not user:
        abort(404)

    if request.method == "POST":

        status = request.form.get("status")

        if status not in ("active", "inactive"):
            flash("Invalid account status.", "error")

            return redirect(
                url_for("users.edit", user_id=user_id)
            )

        try:

            UserService.update_user(
                user_id=user_id,
                actor_id=current_user.id,
                full_name=request.form.get("full_name", ""),
                email=request.form.get("email", ""),
                role=request.form.get("role", ""),
                is_active=(status == "active")
            )

        except ValueError as error:

            flash(str(error), "error")

            return redirect(
                url_for("users.edit", user_id=user_id)
            )

        flash("User updated successfully.", "success")

        return redirect(url_for("users.index"))

    return render_template(
        "users/edit.html",
        user=user,
        roles=list(UserRole)
    )



@users_bp.post("/<int:user_id>/reset-password")
@roles_required(UserRole.ADMIN)
def reset_password(user_id):

    password = request.form.get("password", "")
    confirm_password = request.form.get(
        "confirm_password", ""
    )

    if password != confirm_password:

        flash("Passwords do not match.", "error")

        return redirect(
            url_for("users.edit", user_id=user_id)
        )

    try:

        UserService.reset_password(
            user_id=user_id,
            actor_id=current_user.id,
            new_password=password
        )

    except ValueError as error:

        flash(str(error), "error")

        return redirect(
            url_for("users.edit", user_id=user_id)
        )

    flash("Password reset successfully.", "success")

    return redirect(url_for("users.index"))
