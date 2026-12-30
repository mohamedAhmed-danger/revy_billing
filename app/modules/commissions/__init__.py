"""Sales commissions on collected implementation fees."""
from sqlalchemy import inspect

from app.extensions import db


def installed():
    return inspect(db.session.connection()).has_table("commission_earnings")
