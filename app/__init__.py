"""RevyAI Finance application factory."""
import logging
from pathlib import Path

from flask import Flask
from dotenv import load_dotenv

from .config import settings
from .extensions import csrf, db, migrate, login_manager
from .core.database import configure_sqlite
from .core.errors import register_error_handlers
from app.modules.projects import models as project_models
from app.modules.commissions import models as commission_models
from app.modules.expenses.models import Expense, ExpenseCategory
from app.modules.salary_contracts.models import SalaryContract
from app.modules.treasury.models import TreasuryAccount
from app.modules.payroll.models import (
    PayrollPeriod,
    PayrollRecord,
    PayrollAdjustment,
    SalaryAdvance,
    SalaryAdvanceAllocation
)

from app.modules.ledger.models import (
    FinancialTransaction,
    LedgerEntry
)


def create_app(environment=None, config_overrides=None):
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    app = Flask(__name__, instance_relative_config=True)
    app.config.from_mapping(settings(environment))
    if config_overrides:
        app.config.update(config_overrides)

    Path(app.instance_path).mkdir(parents=True, exist_ok=True)
    app.logger.setLevel(logging.DEBUG if app.debug else logging.INFO)

    db.init_app(app)
    with app.app_context():
        configure_sqlite(db.engine, app.config["SQLITE_BUSY_TIMEOUT_MS"])

    migrate.init_app(app, db, render_as_batch=True, compare_type=True)
    csrf.init_app(app)

    login_manager.init_app(app)
    login_manager.login_view = "auth.login"
    login_manager.login_message = "Please login to access this page."
    login_manager.login_message_category = "error"

    from .modules.users.commands import create_admin
    app.cli.add_command(create_admin)

    # Register database models
    from .modules.users.models import User
    from .modules.employees.models import Employee

    @login_manager.user_loader
    def load_user(session_id):
        try:
            user_id, auth_version = session_id.split(":", 1)
            user_id = int(user_id)
            auth_version = int(auth_version)
        except (ValueError, AttributeError):
            return None

        user = db.session.get(User, user_id)

        if user is None:
            return None

        if not user.is_active:
            return None

        if user.auth_version != auth_version:
            return None

        return user

    from .modules.auth import auth_bp
    app.register_blueprint(auth_bp)

    from .modules.main import main_bp
    app.register_blueprint(main_bp)

    from .modules.users.routes import users_bp
    app.register_blueprint(users_bp)

    from app.modules.employees.routes import employees_bp
    app.register_blueprint(employees_bp)

    from app.modules.salary_contracts.routes import salary_contracts_bp
    app.register_blueprint(salary_contracts_bp)

    from app.modules.payroll.routes import payroll_bp
    app.register_blueprint(payroll_bp)

    from app.modules.expenses.routes import expenses_bp
    app.register_blueprint(expenses_bp)

    from app.modules.projects.routes import projects_bp
    app.register_blueprint(projects_bp)

    from app.modules.commissions.routes import commissions_bp
    app.register_blueprint(commissions_bp)

    from app.modules.subscriptions.routes import subscriptions_bp
    app.register_blueprint(subscriptions_bp)
    from app.modules.subscriptions.commands import subscription_cycle
    app.cli.add_command(subscription_cycle)

    from app.modules.payroll.advance_routes import advances_bp
    app.register_blueprint(advances_bp)

    from app.modules.treasury.routes import treasury_bp
    from app.core.money import format_money
    app.register_blueprint(treasury_bp)
    app.add_template_filter(format_money, "money")

    register_error_handlers(app)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'",
        )
        return response

    return app