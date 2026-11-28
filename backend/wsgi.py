"""The entry point for `flask run` and for gunicorn (`gunicorn wsgi:app`)."""

from app import create_app

app = create_app()
