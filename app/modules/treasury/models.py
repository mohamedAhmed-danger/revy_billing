
from datetime import datetime, timezone

from app.extensions import db
from app.modules.treasury.enums import TreasuryAccountType


class TreasuryAccount(db.Model):

    __tablename__ = "treasury_accounts"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    name = db.Column(
        db.String(120, collation="NOCASE"),
        nullable=False,
        unique=True
    )

    account_type = db.Column(
        db.Enum(
            TreasuryAccountType,
            values_callable=lambda obj: [
                item.value for item in obj
            ],
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            name="treasury_account_type"
        ),
        nullable=False
    )

    is_collection = db.Column(db.Boolean, nullable=False, server_default="0", default=False)

    @property
    def kind(self):
        return "collection" if self.is_collection else self.account_type.value

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    created_by_user_id = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="RESTRICT"
        ),
        nullable=False
    )

    created_at = db.Column(
        db.DateTime(timezone=True),
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    created_by = db.relationship("User")

    def __repr__(self):

        return f"<TreasuryAccount {self.name}>"
