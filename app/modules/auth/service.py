from sqlalchemy import select

from app.extensions import db
from app.modules.users.models import User


class AuthService:

    @staticmethod
    def authenticate(
        email: str,
        password: str
    ) -> User | None:

        email = email.strip().lower()

        statement = select(User).where(
            User.email == email
        )

        user = db.session.scalar(statement)

        if user is None:
            return None

        if not user.is_active:
            return None

        if not user.check_password(password):
            return None

        return user