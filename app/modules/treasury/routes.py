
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
from uuid import uuid4

from app.core.permissions import roles_required

from app.modules.users.enums import UserRole

from app.modules.treasury.enums import (
    TreasuryAccountType
)

from app.modules.treasury.service import (
    TreasuryService
)


treasury_bp = Blueprint(
    "treasury",
    __name__,
    url_prefix="/treasury"
)


@treasury_bp.get("/")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def index():

    accounts = TreasuryService.get_accounts()

    total_balance = sum(
        balance for account, balance in accounts if account.kind != 'instapay'
    )

    return render_template(
        "treasury/index.html",
        accounts=accounts,
        total_balance=total_balance,
        account_types=["cash", "bank", "collection"],
        transfer_reference=uuid4().hex
    )


@treasury_bp.post("/create")
@roles_required(UserRole.ADMIN)
def create():

    try:

        TreasuryService.create_account(
            name=request.form.get("name", ""),
            account_type=request.form.get(
                "account_type", ""
            ),
            opening_balance=request.form.get(
                "opening_balance", "0"
            ),
            created_by_user_id=current_user.id
        )

    except ValueError as error:

        flash(str(error), "error")

    else:

        flash(
            "Treasury account created successfully.",
            "success"
        )

    return redirect(
        url_for("treasury.index")
    )


@treasury_bp.get("/<int:account_id>")
@roles_required(
    UserRole.ADMIN,
    UserRole.ACCOUNTANT
)
def detail(account_id):

    account = TreasuryService.get_account(
        account_id
    )

    if not account:
        abort(404)

    balance = TreasuryService.get_balance(
        account_id
    )

    entries = TreasuryService.get_account_history(
        account_id
    )

    return render_template(
        "treasury/detail.html",
        account=account,
        balance=balance,
        entries=entries
    )


@treasury_bp.post("/transfer")
@roles_required(UserRole.ACCOUNTANT)
def transfer():

    try:

        TreasuryService.transfer_funds(
            from_account_id=request.form.get(
                "from_account_id", ""
            ),
            to_account_id=request.form.get(
                "to_account_id", ""
            ),
            amount=request.form.get("amount", ""),
            request_reference=request.form.get(
                "request_reference", ""
            ),
            description=request.form.get(
                "description", ""
            ),
            created_by_user_id=current_user.id
        )

    except ValueError as error:

        flash(str(error), "error")

    else:

        flash(
            "Funds transferred successfully.",
            "success"
        )

    return redirect(
        url_for("treasury.index")
    )
