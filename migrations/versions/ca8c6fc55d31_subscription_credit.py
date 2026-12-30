"""Add carried credit and initialize previously delivered subscriptions."""
from calendar import monthrange
from datetime import date, timedelta
import json

from alembic import op
import sqlalchemy as sa

revision = "ca8c6fc55d31"
down_revision = "9fdb97cad0f0"
branch_labels = None
depends_on = None


def upgrade():
    columns = sa.inspect(op.get_bind()).get_columns("subscription_periods")
    if not any(col["name"] == "credit_in_minor" for col in columns):
        op.execute("ALTER TABLE subscription_periods ADD COLUMN credit_in_minor "
                   "BIGINT NOT NULL DEFAULT 0 CHECK (credit_in_minor >= 0)")
    backfill_deliveries()


def downgrade():
    op.execute("ALTER TABLE subscription_periods DROP COLUMN credit_in_minor")


def backfill_deliveries():
    conn = op.get_bind()
    # Preserve the fee at delivery. Subsequent cycles use the approved fee.
    deliveries = conn.execute(sa.text("""
        SELECT p.id, p.delivered_on, a.id AS agreement_id, a.client_id, a.subscription_minor
        FROM projects p JOIN agreements a ON a.id = (
            SELECT COALESCE(MAX(CASE WHEN date(v.created_at) <= p.delivered_on THEN v.id END), MIN(v.id))
            FROM agreements v WHERE v.project_id = p.id
        )
        WHERE p.delivered_on IS NOT NULL AND NOT EXISTS (
            SELECT 1 FROM subscriptions s WHERE s.project_id = p.id
        )
    """)).mappings().all()
    for item in deliveries:
        due = date.fromisoformat(item["delivered_on"])
        month = due.month % 12 + 1
        year = due.year + (due.month == 12)
        renewal = date(year, month, min(due.day, monthrange(year, month)[1]))
        key = conn.execute(sa.text("""
            INSERT INTO subscriptions (client_id, project_id, started_on, anchor_day, grace_days)
            VALUES (:client, :project, :day, :anchor, 7)
        """), dict(client=item["client_id"], project=item["id"], day=due.isoformat(), anchor=due.day)).lastrowid
        terms = [dict(agreement_id=item["agreement_id"], fee_minor=item["subscription_minor"])]
        conn.execute(sa.text("""
            INSERT INTO subscription_periods
                (subscription_id, due_on, next_due, grace_until, fee_minor, credit_in_minor, terms)
            VALUES (:key, :day, :renewal, :grace, :fee, 0, :terms)
        """), dict(key=key, day=due.isoformat(), renewal=renewal.isoformat(),
                   grace=(due + timedelta(days=7)).isoformat(),
                   fee=item["subscription_minor"], terms=json.dumps(terms)))
        conn.execute(sa.text("""
            INSERT INTO billing_events
                (subscription_id, created_at, effective_on, action, "after")
            VALUES (:key, CURRENT_TIMESTAMP, :day, 'Delivery imported', :details)
        """), dict(key=key, day=due.isoformat(), details=json.dumps(terms[0])))

