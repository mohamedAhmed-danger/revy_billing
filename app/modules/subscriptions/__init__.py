"""Monthly billing and read-only per-project monitoring."""
from sqlalchemy import inspect

from app.extensions import db


def installed():
    """Keep the approved project workflows usable until the Batch 3 upgrade."""
    inspector = inspect(db.session.connection())
    return inspector.has_table("subscription_periods") and any(
        col["name"] == "credit_in_minor" for col in inspector.get_columns("subscription_periods")
    )
