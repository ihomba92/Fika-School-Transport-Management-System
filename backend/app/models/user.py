import enum
import uuid
from datetime import datetime

from sqlalchemy import DateTime, Enum, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from werkzeug.security import check_password_hash, generate_password_hash

from app.extensions import db


class Role(str, enum.Enum):
    PARENT = "parent"
    DRIVER = "driver"
    ADMIN = "admin"


# Checked when an email has no account, so a wrong email takes as long as a
# wrong password (nobody can time the answer to find out who has an account).
_DUMMY_HASH = generate_password_hash("not-a-real-password")


class User(db.Model):
    """Everyone who signs in: parents, drivers and the transport office."""

    __tablename__ = "users"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid.uuid4)
    role: Mapped[Role] = mapped_column(
        Enum(Role, name="user_role", values_callable=lambda roles: [r.value for r in roles])
    )
    name: Mapped[str] = mapped_column(String(100))
    # Always stored in lower case, so Jane@Example.com and jane@example.com
    # are the same account.
    email: Mapped[str] = mapped_column(String(254), unique=True)
    phone: Mapped[str | None] = mapped_column(String(13))
    # Null for accounts that only sign in with Google.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True)
    email_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    language: Mapped[str] = mapped_column(String(2), default="en", server_default="en")
    # When the person agreed to the Terms and Privacy notice, and which version.
    consented_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consent_version: Mapped[str | None] = mapped_column(String(20))
    is_active: Mapped[bool] = mapped_column(default=True, server_default="true")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    refresh_tokens = relationship(
        "RefreshToken", back_populates="user", cascade="all, delete-orphan"
    )

    @property
    def is_verified(self):
        return self.email_verified_at is not None

    def set_password(self, password):
        # scrypt, Werkzeug's default: slow on purpose, salted.
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        if not self.password_hash:
            check_password_hash(_DUMMY_HASH, password)
            return False
        return check_password_hash(self.password_hash, password)

    @staticmethod
    def check_unknown_password(password):
        check_password_hash(_DUMMY_HASH, password)
        return False

    def to_json(self):
        """The contract's User schema."""
        return {
            "name": self.name,
            "email": self.email,
            "role": self.role.value,
            "language": self.language,
        }

    def __repr__(self):
        return f"<User {self.email} ({self.role.value})>"
