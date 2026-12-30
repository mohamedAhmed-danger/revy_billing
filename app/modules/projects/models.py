from datetime import datetime, timezone

from app.extensions import db


class Created:
    id = db.Column(db.Integer, primary_key=True)
    created_by_user_id = db.Column(db.ForeignKey("users.id"), nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=lambda: datetime.now(timezone.utc))


class Client(Created, db.Model):
    __tablename__ = "clients"
    name = db.Column(db.String(150, collation="NOCASE"), nullable=False, unique=True)
    contact = db.Column(db.String(200), nullable=False)


class Project(Created, db.Model):
    __tablename__ = "projects"
    status = db.Column(db.String(24), nullable=False, default="submitted")
    delivered_on = db.Column(db.Date)
    salesperson_id = db.Column(db.ForeignKey("employees.id"), nullable=False)
    salesperson = db.relationship("Employee")
    agreements = db.relationship("Agreement", order_by="Agreement.id.desc()")
    changes = db.relationship("ProjectChange", order_by="ProjectChange.id.desc()")
    attachments = db.relationship("Attachment")
    collections = db.relationship("Collection", order_by="Collection.id")

    @property
    def current(self):
        return self.agreements[0]

    def collected(self, sequence):
        row = next(i for i in self.current.installments if i.sequence == sequence)
        return sum(c.entry.amount_minor for c in self.collections
                   if c.installment.identity == row.identity and not c.entry.transaction.reversal)


class Agreement(Created, db.Model):
    __tablename__ = "agreements"
    __table_args__ = (
        db.CheckConstraint("price_minor > 0 AND subscription_minor >= 0", name="agreement_amounts"),
        db.CheckConstraint("commission_bps BETWEEN 0 AND 10000", name="agreement_rate"),
    )
    project_id = db.Column(db.ForeignKey("projects.id"), nullable=False, index=True)
    client_id = db.Column(db.ForeignKey("clients.id"), nullable=False)
    client = db.relationship("Client")
    name = db.Column(db.String(150), nullable=False)
    endpoint = db.Column(db.String(500), nullable=False)
    price_minor = db.Column(db.BigInteger, nullable=False)
    subscription_minor = db.Column(db.BigInteger, nullable=False)
    commission_bps = db.Column(db.Integer, nullable=False)

    installments = db.relationship("Installment", order_by="Installment.sequence")

    def snapshot(self):
        return dict(client_id=self.client_id, name=self.name, endpoint=self.endpoint,
                    price_minor=self.price_minor, subscription_minor=self.subscription_minor,
                    commission_bps=self.commission_bps, plan=[i.snapshot() for i in self.installments])


class ProjectChange(Created, db.Model):
    __tablename__ = "project_changes"
    project_id = db.Column(db.ForeignKey("projects.id"), nullable=False, index=True)
    base_id = db.Column(db.ForeignKey("agreements.id"), nullable=False)
    proposed = db.Column(db.JSON, nullable=False)
    reason = db.Column(db.String(255), nullable=False)
    state = db.Column(db.String(20), nullable=False, default="accountant")


class Attachment(Created, db.Model):
    __tablename__ = "project_attachments"
    project_id = db.Column(db.ForeignKey("projects.id"), nullable=False, index=True)
    change_id = db.Column(db.ForeignKey("project_changes.id"))
    change = db.relationship("ProjectChange")
    filename = db.Column(db.String(200), nullable=False)
    content = db.deferred(db.Column(db.LargeBinary, nullable=False))


class Installment(db.Model):
    __tablename__ = "installments"
    __table_args__ = (
        db.UniqueConstraint("agreement_id", "sequence"),
        db.CheckConstraint("amount_minor >= 0 AND sequence > 0", name="valid_installment"),
    )
    id = db.Column(db.Integer, primary_key=True)
    agreement_id = db.Column(db.ForeignKey("agreements.id"), nullable=False)
    origin_id = db.Column(db.ForeignKey("installments.id"))
    sequence = db.Column(db.Integer, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    amount_minor = db.Column(db.BigInteger, nullable=False)
    condition = db.Column(db.String(16), nullable=False)
    due_date = db.Column(db.String(10))

    @property
    def identity(self):
        return self.origin_id or self.id

    def snapshot(self):
        return dict(sequence=self.sequence, name=self.name, amount_minor=self.amount_minor,
                    condition=self.condition, due_date=self.due_date)


class Collection(db.Model):
    __tablename__ = "project_collections"
    id = db.Column(db.Integer, primary_key=True)
    project_id = db.Column(db.ForeignKey("projects.id"), nullable=False, index=True)
    agreement_id = db.Column(db.ForeignKey("agreements.id"), nullable=False)
    entry_id = db.Column(db.ForeignKey("ledger_entries.id"), nullable=False, unique=True)
    entry = db.relationship("LedgerEntry")
    receipt = db.Column(db.String(80, collation="NOCASE"), unique=True)
    installment_id = db.Column(db.ForeignKey("installments.id"), nullable=False)
    installment = db.relationship("Installment")
    channel = db.Column(db.String(16), nullable=False)


class Correction(Created, db.Model):
    __tablename__ = "payment_corrections"
    original_id = db.Column(db.ForeignKey("financial_transactions.id"), nullable=False)
    original = db.relationship("FinancialTransaction", foreign_keys=[original_id])
    replacement_id = db.Column(db.ForeignKey("financial_transactions.id"), unique=True)
    account_id = db.Column(db.ForeignKey("treasury_accounts.id"), nullable=False)
    account = db.relationship("TreasuryAccount", foreign_keys=[account_id])
    amount_minor = db.Column(db.BigInteger, nullable=False)
    installment_id = db.Column(db.ForeignKey("installments.id"))
    installment = db.relationship("Installment")
    destination = db.relationship("TreasuryAccount", foreign_keys="Correction.destination_id")
    destination_id = db.Column(db.ForeignKey("treasury_accounts.id"))
    channel = db.Column(db.String(16))
    reason = db.Column(db.String(255), nullable=False)
    state = db.Column(db.String(20), default="pending", nullable=False)


class Audit(Created, db.Model):
    __tablename__ = "business_audit"
    project_id = db.Column(db.ForeignKey("projects.id"), index=True)
    event = db.Column(db.String(80), nullable=False)
    before = db.Column(db.JSON)
    after = db.Column(db.JSON)
    actor = db.relationship("User")
