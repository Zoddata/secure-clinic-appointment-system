"""Configuration, loaded from environment variables.

Why this file exists: secrets and deployment settings must not be written
into the code. Local development uses safe fallbacks; production must set
real values (see .env.example and docs/requirements-spec.md).

Stage 2 note: Flask does NOT read a `.env` file by itself. The
`python-dotenv` package loads it in `clinic_app/__init__.py` before
this config is read, and `create_app()` then copies the values from
the environment over the defaults below. That is why the Stage 1
message ("There are .env files present...") appeared: the file was
there, but nothing was loading it.
"""
import os
from datetime import timedelta


class Config:
    # Flask signs session cookies with this. It must be set — see the
    # startup check in clinic_app/__init__.py. The fallback below only
    # exists so automated tests can run without a real secret.
    SECRET_KEY = os.environ.get("SECRET_KEY", "dev-secret-change-me")

    # Fernet key for appointment reasons and clinical notes. Wired up in
    # Stage 6; crypto.py already validates the format in Stage 1.
    ENCRYPTION_KEY = os.environ.get("CLINIC_ENCRYPTION_KEY", "")

    # Session cookies: HttpOnly stops JavaScript reading the cookie,
    # SameSite=Lax stops most cross-site cookie sending, Secure (HTTPS
    # only) is on in production and off for local http:// development.
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = os.environ.get("SESSION_COOKIE_SECURE", "0") == "1"
    # Sessions expire after 30 minutes. Stage 2 sets session.permanent
    # at sign-in so this lifetime applies (Flask needs a timedelta).
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=30)

    # SQLite files live in Flask's instance folder (outside the package,
    # excluded from Git). Two files by design — see db.py.
    APP_DB_FILENAME = "clinic.db"
    AUDIT_DB_FILENAME = "audit.db"
