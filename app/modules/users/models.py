from datetime import datetime, timezone

from flask_login import UserMixin
from werkzeug.security import (
    generate_password_hash,
    check_password_hash,
)

from app.extensions import db
from app.modules.users.enums import UserRole


class User(UserMixin, db.Model):

    __tablename__ = "users"

    id = db.Column(
        db.Integer,
        primary_key=True
    )

    full_name = db.Column(
        db.String(150),
        nullable=False
    )

    email = db.Column(
        db.String(255),
        unique=True,
        nullable=False
    )

    password_hash = db.Column(
        db.String(255),
        nullable=False
    )

    role = db.Column(
        db.Enum(
            UserRole,
            values_callable=lambda enum: [
                item.value for item in enum
            ],
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            name="user_role"
        ),
        nullable=False
    )

    is_active = db.Column(
        db.Boolean,
        nullable=False,
        default=True
    )

    created_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc)
    )

    updated_at = db.Column(
        db.DateTime,
        nullable=False,
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc)
    )
    auth_version = db.Column(
    db.Integer,
    nullable=False,
    default=1,
    server_default="1"
    )
    employee = db.relationship(
        "Employee",
        back_populates="user",
        uselist=False
    )

    def set_password(self, password: str):
        self.password_hash = generate_password_hash(password)
    def get_id(self):
        return f"{self.id}:{self.auth_version}"

    def check_password(self, password: str) -> bool:
        return check_password_hash(
            self.password_hash,
            password
        )

    def __repr__(self):
        return f"<User {self.email}>"