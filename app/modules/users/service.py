import re

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import aliased
from werkzeug.security import generate_password_hash

from app.extensions import db
from app.modules.users.enums import UserRole
from app.modules.users.models import User


from app.modules.projects.models import Audit


def access_snapshot(user):
    return dict(user_id=user.id, full_name=user.full_name, email=user.email, role=user.role,
                active=user.is_active, auth_version=user.auth_version)


class UserService:

    @staticmethod
    def get_all_users():
        return db.session.scalars(
            select(User).order_by(User.id.desc())
        ).all()

    @staticmethod
    def get_user_by_id(user_id: int):
        return db.session.get(User, user_id)

    @staticmethod
    def get_user_by_email(email: str):
        return db.session.scalar(
            select(User).where(
                User.email == email.strip().lower()
            )
        )

    @classmethod
    def create_user(
        cls,
        full_name: str,
        email: str,
        password: str,
        actor_id: int,
        role: str
    ):
        full_name = full_name.strip()
        email = email.strip().lower()

        if not full_name:
            raise ValueError("Full name is required.")

        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Invalid email address.")

        if not 5 <= len(password) <= 128:
            raise ValueError("Password must be between 5 and 128 characters.")

        try:
            user_role = UserRole(role)
        except ValueError:
            raise ValueError("Invalid user role.")

        if cls.get_user_by_email(email):
            raise ValueError("Email already exists.")

        user = User(
            full_name=full_name,
            email=email,
            role=user_role,
            is_active=True
        )
        user.set_password(password)

        try:
            db.session.add(user)
            db.session.flush()
            db.session.add(Audit(created_by_user_id=actor_id, event="User created",
                                 after=access_snapshot(user)))
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            raise ValueError("User could not be created. Check duplicate data.")

        return user

    @staticmethod
    def _admin_update(
        user_id: int,
        actor_id: int,
        values: dict
    ):
        actor = aliased(User)

        active_admin_exists = (
            select(actor.id)
            .where(
                actor.id == actor_id,
                actor.role == UserRole.ADMIN,
                actor.is_active.is_(True)
            )
            .exists()
        )

        statement = (
            update(User)
            .where(
                User.id == user_id,
                active_admin_exists
            )
            .values(
                **values,
                auth_version=User.auth_version + 1
            )
            .execution_options(synchronize_session=False)
        )

        try:
            db.session.execute(update(User).where(User.id == user_id)
                               .values(id=User.id).execution_options(synchronize_session=False))
            previous = db.session.get(User, user_id, populate_existing=True)
            before = access_snapshot(previous) if previous else None
            result = db.session.execute(statement)

            if result.rowcount != 1:
                raise ValueError("User not found or permission denied.")
            updated = db.session.get(User, user_id, populate_existing=True)
            event = "Password reset" if "password_hash" in values else "User updated"
            db.session.add(Audit(created_by_user_id=actor_id, event=event,
                                 before=before, after=access_snapshot(updated)))

            db.session.commit()

        except IntegrityError:
            db.session.rollback()
            raise ValueError("Duplicate or invalid user data.")

        except Exception:
            db.session.rollback()
            raise

    @classmethod
    def update_user(
        cls,
        user_id: int,
        actor_id: int,
        full_name: str,
        email: str,
        role: str,
        is_active: bool
    ):
        full_name = full_name.strip()
        email = email.strip().lower()

        if not full_name:
            raise ValueError("Full name is required.")

        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email):
            raise ValueError("Invalid email address.")

        try:
            user_role = UserRole(role)
        except ValueError:
            raise ValueError("Invalid user role.")

        if user_id == actor_id:
            if not is_active:
                raise ValueError("You cannot deactivate your own account.")

            if user_role != UserRole.ADMIN:
                raise ValueError("You cannot remove your own admin role.")

        existing_user = cls.get_user_by_email(email)

        if existing_user and existing_user.id != user_id:
            raise ValueError("Email already exists.")

        cls._admin_update(
            user_id=user_id,
            actor_id=actor_id,
            values={
                "full_name": full_name,
                "email": email,
                "role": user_role,
                "is_active": is_active
            }
        )

    @classmethod
    def reset_password(
        cls,
        user_id: int,
        actor_id: int,
        new_password: str
    ):
        if not 5 <= len(new_password) <= 128:
            raise ValueError("Password must be between 5 and 128 characters.")

        cls._admin_update(
            user_id=user_id,
            actor_id=actor_id,
            values={
                "password_hash": generate_password_hash(new_password)
            }
        )