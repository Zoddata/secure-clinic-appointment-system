"""Authentication helpers: who is signed in, and who may do what.

These are the only functions routes use to check a user. Every check
happens on the server, on every request — hiding a link in a template
is never treated as protection.

- current_user(): the signed-in user, or None. An account that has
  been deactivated returns None even if an old session cookie still
  exists, so deactivation takes effect immediately.
- login_required: redirects signed-out visitors to the sign-in page.
- role_required("patient", ...): returns 403 unless the signed-in
  user has one of the listed roles.
- limiter: login rate limiting (Flask-Limiter, in-memory store).
  Five failed sign-in attempts for one email + IP address in
  5 minutes, then the 6th attempt gets a 429 response. The store is
  in memory, so it resets when the app restarts; a multi-server
  deployment would need a shared store such as Redis.
"""
import re
from functools import wraps

from flask import abort, flash, redirect, request, session, url_for
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address

from .db import get_app_db

# One limiter for the whole app; create_app() wires it to each app
# instance and resets its in-memory store (see __init__.py).
limiter = Limiter(key_func=get_remote_address, default_limits=[],
                  storage_uri="memory://")


def login_rate_key():
    """Rate-limit key: one budget per email address + IP address.

    Using the email as well as the IP stops one attacker locking out
    every user behind a shared IP, and stops one IP hammering many
    different accounts without limit.
    """
    email = (request.form.get("email") or "").strip().lower()
    return f"{get_remote_address()}|{email}"


def valid_email(email):
    return re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", email or "") is not None


def get_user_by_email(email):
    return get_app_db().execute(
        "SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def current_user():
    """Signed-in user, or None (signed out, unknown id, or inactive)."""
    if "user_id" not in session:
        return None
    user = get_app_db().execute(
        "SELECT * FROM users WHERE id = ?", (session["user_id"],)).fetchone()
    if user is None or not user["is_active"]:
        return None
    return user


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user() is None:
            flash("Please sign in first.")
            return redirect(url_for("main.login"))
        return view(*args, **kwargs)
    return wrapped


def role_required(*roles):
    """Deny with 403 unless the user has one of the listed roles."""
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            user = current_user()
            if user is None or user["role"] not in roles:
                abort(403)
            return view(*args, **kwargs)
        return wrapped
    return decorator
