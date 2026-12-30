from flask import Blueprint, current_app, jsonify, render_template
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from app.extensions import db
from flask_login import login_required
main_bp = Blueprint("main", __name__)


@main_bp.get("/")
@login_required
def index():
    return render_template("index.html")


@main_bp.get("/api/health")
def health():
    """Liveness check: the application can respond."""
    return jsonify(status="ok", service="revy-finance")


@main_bp.get("/api/ready")
def ready():
    """Readiness check: the database accepts a query."""
    try:
        with db.engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except SQLAlchemyError:
        current_app.logger.exception("Database readiness check failed")
        return jsonify(status="unavailable", database="unavailable"), 503
    return jsonify(status="ok", database="connected")
