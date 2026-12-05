"""Local commands to create staff accounts.

Staff accounts (clinician / administrator) can never be created by
public registration — registration always creates a Patient. The first
administrator is created here, on the server, by someone with access
to the terminal.

No passwords are written in the code. Both commands prompt for the
password with hidden input (nothing is shown as you type) and ask
you to type it twice.

    flask --app run create-admin
    flask --app run create-clinician
"""
from datetime import datetime, timezone

import click
from flask.cli import with_appcontext
from werkzeug.security import generate_password_hash

from .auth import valid_email
from .db import get_app_db


def _create_staff_account(email, name, password, role):
    """Insert one staff user. Raises ClickException on bad input."""
    email = (email or "").strip().lower()
    name = (name or "").strip()
    if not valid_email(email):
        raise click.ClickException("Enter a valid email address.")
    if not (1 <= len(name) <= 100):
        raise click.ClickException("Name must be 1-100 characters.")
    if len(password) < 8:
        raise click.ClickException("Password must be at least 8 characters.")
    db = get_app_db()
    if db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone():
        raise click.ClickException(f"An account already exists for {email}.")
    db.execute(
        "INSERT INTO users (name, email, password_hash, role, is_active, created_at)"
        " VALUES (?, ?, ?, ?, 1, ?)",
        (name, email, generate_password_hash(password), role,
         datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")))
    db.commit()
    click.echo(f"{role.capitalize()} account created for {email}.")


@click.command("create-admin")
@click.option("--email", prompt="Email")
@click.option("--name", prompt="Full name", default="Administrator")
@click.password_option(prompt=True, confirmation_prompt=True)
@with_appcontext
def create_admin(email, name, password):
    """Create the first administrator account (hidden password prompt)."""
    _create_staff_account(email, name, password, "administrator")


@click.command("create-clinician")
@click.option("--email", prompt="Email")
@click.option("--name", prompt="Full name", default="Clinician")
@click.password_option(prompt=True, confirmation_prompt=True)
@with_appcontext
def create_clinician(email, name, password):
    """Create a fictional clinician account for testing."""
    _create_staff_account(email, name, password, "clinician")
