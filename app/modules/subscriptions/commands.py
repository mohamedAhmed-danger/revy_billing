import time

import click
from flask import current_app
from flask.cli import with_appcontext
from sqlalchemy import select

from app.extensions import db
from app.modules.projects.models import Project
from . import billing, installed, monitor


def run_cycle():
    billing.process_due()
    ids = db.session.scalars(select(Project.id).order_by(Project.id)).all()
    failures = 0
    for key in ids:
        try:
            project = db.session.get(Project, key)
            if project.current.endpoint and not monitor.sync(key):
                failures += 1
        except Exception:
            # Don't include response bodies or credentials in operational logs.
            current_app.logger.error("Monitoring failed for project %s", key)
            failures += 1
        finally:
            db.session.remove()
    return failures


@click.command("subscription-cycle")
@click.option("--interval", type=click.IntRange(min=30), help="Repeat every N seconds.")
@with_appcontext
def subscription_cycle(interval):
    """Process due periods and reconcile configured remote services."""
    if not installed():
        raise click.ClickException("Upgrade to ca8c6fc55d31 before starting the worker.")
    while True:
        try:
            failures = run_cycle()
            click.echo(f"Billing processed. Monitoring failures {failures}.")
            if failures and not interval:
                raise click.ClickException("Review monitoring history.")
        except Exception:
            if not interval:
                raise
            current_app.logger.error("Subscription cycle failed. Will retry.")
        finally:
            db.session.remove()
        if not interval:
            break
        time.sleep(interval)
