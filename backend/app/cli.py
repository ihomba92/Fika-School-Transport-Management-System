"""Commands for the terminal: `flask seed`."""

import click

from app.clock import now
from app.extensions import db
from app.models import Role, User

# The same accounts as the front end's sample data (src/data/sample-accounts.js),
# so the end-to-end tests can log in to the real API. Development only.
SAMPLE_PASSWORD = "Fika2026!"
SAMPLE_ACCOUNTS = [
    ("admin@example.com", "Grace Wanjiru", Role.ADMIN, "+254709112200", True),
    ("driver@example.com", "Peter Otieno", Role.DRIVER, "+254711204551", True),
    ("parent@example.com", "Jane Mwangi", Role.PARENT, "+254722118340", True),
    ("new.parent@example.com", "Esther Mutiso", Role.PARENT, "+254733905112", False),
]


def seed_sample_accounts():
    added = 0
    for email, name, role, phone, verified in SAMPLE_ACCOUNTS:
        if db.session.scalar(db.select(User).where(User.email == email)):
            continue
        user = User(
            email=email,
            name=name,
            role=role,
            phone=phone,
            email_verified_at=now() if verified else None,
            consented_at=now(),
            consent_version="2026-11-27",
        )
        user.set_password(SAMPLE_PASSWORD)
        db.session.add(user)
        added += 1
    db.session.commit()
    return added


def register_commands(app):
    @app.cli.command("seed")
    def seed():
        """Add the sample accounts (password Fika2026!). Safe to run twice."""
        import os

        if os.environ.get("FIKA_ENV") == "production":
            raise click.ClickException("Sample accounts are for development only.")
        added = seed_sample_accounts()
        click.echo(f"Added {added} sample accounts. Password for all: {SAMPLE_PASSWORD}")
