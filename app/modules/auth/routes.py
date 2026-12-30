from flask import (
    Blueprint,
    render_template,
    request,
    redirect,
    url_for,
    flash,
    session
)

from flask_login import (
    login_user,
    logout_user,
    current_user,
    login_required
)

from app.modules.auth.service import AuthService


auth_bp = Blueprint(
    "auth",
    __name__,
    url_prefix="/auth"
)


@auth_bp.route("/login", methods=["GET", "POST"])
def login():

    if current_user.is_authenticated:
        return redirect(url_for("main.index"))

    if request.method == "POST":

        email = request.form.get("email", "")
        password = request.form.get("password", "")

        if not email.strip() or not password:
            flash("Please enter email and password.", "error")
            return render_template("auth/login.html")

        user = AuthService.authenticate(
            email=email,
            password=password
        )

        if user is None:
            flash("Invalid email or password.", "error")
            return render_template("auth/login.html")

        session.clear()

        login_user(user)

        return redirect(url_for("main.index"))

    return render_template("auth/login.html")


@auth_bp.post("/logout")
@login_required
def logout():

    logout_user()
    session.clear()

    return redirect(url_for("auth.login"))