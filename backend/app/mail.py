"""Sending email.

Development prints each email (with its link) in the terminal running Flask,
so you can open verification and reset links without a mail account. Tests
keep them in `outbox`. Production will send through Brevo (a later module).
"""

from dataclasses import dataclass

from flask import current_app


@dataclass
class Email:
    to: str
    subject: str
    text: str


outbox: list[Email] = []


def send_email(to, subject, text):
    email = Email(to=to, subject=subject, text=text)
    backend = current_app.config["MAIL_BACKEND"]
    if backend == "memory":
        outbox.append(email)
    elif backend == "console":
        line = "─" * 60
        current_app.logger.warning(f"\n{line}\nEmail to {to}: {subject}\n\n{text}\n{line}")
    else:
        raise RuntimeError(f"Unknown MAIL_BACKEND {backend!r}")
