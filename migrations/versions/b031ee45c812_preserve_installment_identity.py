"""Carry collected installment identities across agreement versions."""

from alembic import op

revision = "b031ee45c812"
down_revision = "a239901fa863"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("ALTER TABLE installments ADD COLUMN origin_id INTEGER REFERENCES installments(id)")
    # Earlier versions carried active receipts by project and sequence.
    # Start each chain at its first still-effective receipt's agreement.
    op.execute("""
        WITH origins AS (
            SELECT c.project_id, i.sequence, MIN(c.agreement_id) AS first_agreement
            FROM project_collections c
            JOIN installments i ON i.id = c.installment_id
            JOIN ledger_entries e ON e.id = c.entry_id
            LEFT JOIN financial_transactions r ON r.reversal_of_id = e.transaction_id
            WHERE r.id IS NULL
            GROUP BY c.project_id, i.sequence
        )
        UPDATE installments AS target SET origin_id = root.id
        FROM origins o
        JOIN agreements a ON a.project_id = o.project_id AND a.id > o.first_agreement
        JOIN installments root ON root.agreement_id = o.first_agreement AND root.sequence = o.sequence
        WHERE target.agreement_id = a.id AND target.sequence = o.sequence
    """)


def downgrade():
    op.execute("ALTER TABLE installments DROP COLUMN origin_id")
