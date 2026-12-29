"""RevyAI Finance application factory."""
import logging
from pathlib import Path

from flask import Flask
from dotenv import load_dotenv

from .config import settings
from .extensions import csrf, db, migrate
from .core.database import configure_sqlite
from .core.errors import register_error_handlers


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

    from .modules.main import main_bp
    app.register_blueprint(main_bp)
    register_error_handlers(app)

    @app.after_request
    def security_headers(response):
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "same-origin")
        response.headers.setdefault("Content-Security-Policy", "default-src 'self'; object-src 'none'; base-uri 'self'; frame-ancestors 'none'; form-action 'self'")
        return response

    return app
