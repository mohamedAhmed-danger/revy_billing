import click

from flask.cli import with_appcontext
from sqlalchemy import select

from app.extensions import db
from app.modules.users.models import User
from app.modules.users.enums import UserRole


@click.command("create-admin")
@with_appcontext
def create_admin():

    full_name = click.prompt("Full name").strip()

    email = click.prompt("Email").strip().lower()

    password = click.prompt(
        "Password",
        hide_input=True,
        confirmation_prompt=True
    )

    if not full_name or not email:
        raise click.ClickException(
            "Name and email are required."
        )

    if len(password) < 12:
        raise click.ClickException(
            "Password must contain at least 12 characters."
        )

    existing_user = db.session.scalar(
        select(User).where(User.email == email)
    )

    if existing_user:
        raise click.ClickException(
            "Email already exists."
        )

    admin = User(
        full_name=full_name,
        email=email,
        role=UserRole.ADMIN,
        is_active=True
    )

    admin.set_password(password)

    try:
        db.session.add(admin)
        db.session.commit()

    except Exception:
        db.session.rollback()
        raise

    click.echo("Admin created successfully.")