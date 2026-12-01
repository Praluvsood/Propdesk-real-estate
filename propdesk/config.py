import os
from datetime import date


def get_as_of() -> date:
    """Return the configured business date, defaulting to the spec date."""
    return date.fromisoformat(os.environ.get("AS_OF_DATE", "2026-12-01"))


class Config:
    SECRET_KEY = os.environ.get("SECRET_KEY", "development-only-change-me")
    SQLALCHEMY_DATABASE_URI = os.environ.get("DATABASE_URL", "sqlite:///propdesk.db")
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    AUTO_SEED = os.environ.get("AUTO_SEED", "0") == "1"
