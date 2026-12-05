"""Secure Clinic Appointment Management System — COM7033 Assessment 1.

Flask application factory. `create_app()` builds the app so tests can
create a fresh app with temporary databases (see tests/).

Stage 2: registration, sign-in/out, role dashboards, CSRF protection,
login rate limiting, .env loading and the staff-account commands.
Stage 3: patient appointment requests, dashboard list, cancellation,
Fernet encryption of reasons, and audit events for those actions.
Stage 4: preferred appointment times, admin scheduling (assign +
confirm), clinician dashboard list, and the preferred_at migration.
Stage 5: clinician appointment details, encrypted clinical notes,
and marking appointments Completed.
Stage 6: account management, administrator cancellation, archiving,
and the audit history.
"""
import os

# Stage 2 fix: Flask does NOT read a .env file by itself. python-dotenv
# loads it here, before the config module is imported, so values from
# .env reach the app. .env is excluded from Git (.gitignore).
from dotenv import load_dotenv

load_dotenv()

from flask import Flask, render_template  # noqa: E402
from flask_wtf import CSRFProtect  # noqa: E402

from .auth import current_user, limiter  # noqa: E402
from .config import Config  # noqa: E402
from .crypto import make_fernet  # noqa: E402
from .db import close_databases, init_databases  # noqa: E402

csrf = CSRFProtect()

# Secrets that mean "nobody set a real value yet". The app refuses to
# start with one of these outside automated tests.
_PLACEHOLDER_SECRETS = {"dev-secret-change-me", "change-me-to-a-long-random-string"}


def create_app(test_config=None):
    cfg = dict(test_config or {})
    # Tests pass INSTANCE_PATH to isolate databases in a temp folder.
    app = Flask(__name__, instance_relative_config=True,
                instance_path=cfg.pop("INSTANCE_PATH", None))
    app.config.from_object(Config)
    # Environment values (real environment or .env) win over the class
    # defaults above. Test config wins last, so tests stay isolated.
    env_secret = os.environ.get("SECRET_KEY")
    if env_secret:
        app.config["SECRET_KEY"] = env_secret
    # Same provenance rule as SECRET_KEY: the class default was read
    # when the config module was first imported, so it can hold a
    # stale value. Only a key from the environment/.env or the test
    # config counts; otherwise encryption is treated as unconfigured.
    env_enc_key = os.environ.get("CLINIC_ENCRYPTION_KEY")
    if env_enc_key:
        app.config["ENCRYPTION_KEY"] = env_enc_key
    if os.environ.get("SESSION_COOKIE_SECURE") == "1":
        app.config["SESSION_COOKIE_SECURE"] = True
    if cfg:
        app.config.update(cfg)
    if not env_enc_key and "ENCRYPTION_KEY" not in cfg:
        app.config["ENCRYPTION_KEY"] = ""

    # The session secret is required outside automated tests, and it
    # must actually have been provided (environment/.env or test
    # config) — the class fallback and the .env.example placeholder
    # do not count. Fail at startup with a clear message instead of
    # running with no secret or a placeholder one.
    if not app.config.get("TESTING"):
        secret = app.config.get("SECRET_KEY", "")
        provided = bool(env_secret) or ("SECRET_KEY" in cfg)
        if not provided or not secret or secret in _PLACEHOLDER_SECRETS:
            raise RuntimeError(
                "SECRET_KEY is not set to a real value. Copy .env.example "
                "to .env and set SECRET_KEY to a long random string, or "
                "set the SECRET_KEY environment variable.")

    # Load the encryption key now so a bad/missing key fails at startup
    # with a clear message, not halfway through a patient's request.
    # Stage 3 wires it into appointment reasons; clinical notes follow
    # in Stage 5. A missing/invalid key leaves fernet unset, and the
    # request route refuses to store a reason unencrypted.
    try:
        app.extensions["fernet"] = make_fernet(app.config["ENCRYPTION_KEY"])
    except ValueError:
        app.extensions["fernet"] = None

    csrf.init_app(app)
    limiter.init_app(app)
    # Fresh in-memory rate-limit store for this app instance. This
    # matters for tests (each test app starts clean) and is harmless
    # in production (one app, one empty store at startup).
    limiter.reset()

    with app.app_context():
        init_databases(app)

    app.teardown_appcontext(close_databases)

    from . import routes

    app.register_blueprint(routes.bp)

    # Template filters: {{ some_utc_time | london }} shows the stored
    # UTC time in Europe/London; | london_input formats it for a
    # datetime-local form field, | london_date for a date field
    # (see timefmt.py).
    from .timefmt import format_london, utc_to_date, utc_to_input

    app.jinja_env.filters["london"] = format_london
    app.jinja_env.filters["london_input"] = utc_to_input
    app.jinja_env.filters["london_date"] = utc_to_date

    @app.context_processor
    def inject_current_user():
        # Every template can use `current_user` (None when signed out).
        return {"current_user": current_user()}

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template(
            "error.html", code=403, title="Access denied",
            message="You do not have permission to open this page."), 403

    @app.errorhandler(429)
    def too_many_requests(_error):
        return render_template(
            "error.html", code=429, title="Too many attempts",
            message="Too many sign-in attempts. Wait 5 minutes and try again."), 429

    @app.cli.command("init-db")
    def init_db_command():
        """Create (or verify) both database files: flask --app run init-db"""
        init_databases(app)
        print("Databases ready in:", app.instance_path)

    from .cli import create_admin, create_clinician

    app.cli.add_command(create_admin)
    app.cli.add_command(create_clinician)

    return app
