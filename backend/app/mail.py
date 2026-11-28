"""Sending email.

Development prints each email (with its link) in the terminal running Flask,
so you can open verification and reset links without a mail account. Tests
keep them in `outbox`. Production will send through Brevo (a later module).
"""

import re
from dataclasses import dataclass

from flask import current_app

from app.logs import log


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
        # Development only: shows the email's links so you can open them.
        links = re.findall(r"https?://\S+", text)
        log.warning("email.not_sent_printed_instead", to=to, subject=subject, links=links)
    else:
        raise RuntimeError(f"Unknown MAIL_BACKEND {backend!r}")
