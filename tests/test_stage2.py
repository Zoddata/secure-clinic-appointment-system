"""Stage 2 tests — registration, sign-in/out, roles, CSRF, rate limiting.

Run from clinic/:  venv/bin/python -m pytest -q
Uses fresh apps with temporary databases, so the real instance/*.db
files are never touched. CSRF protection is ON in these tests, so
every POST first fetches a token from the matching GET page — exactly
like a browser does.
"""
import re

import pytest
from cryptography.fernet import Fernet
from werkzeug.security import check_password_hash, generate_password_hash

from clinic_app import create_app
from clinic_app.db import get_app_db


@pytest.fixture()
def app(tmp_path):
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "INSTANCE_PATH": str(tmp_path),
    })


@pytest.fixture()
def client(app):
    return app.test_client()


def csrf_token(client, path):
    """Read the CSRF token from a form page, the way a browser would."""
    html = client.get(path, follow_redirects=True).data.decode()
    match = re.search(r'name="csrf_token"[^>]*value="([^"]+)"', html)
    assert match, f"no CSRF token found on {path}"
    return match.group(1)


def post(client, path, data):
    data = dict(data, csrf_token=csrf_token(client, path))
    return client.post(path, data=data, follow_redirects=True)


def register(client, email="patient@example.com", password="Patient123!"):
    return post(client, "/register", {
        "name": "Pat Patient", "email": email,
        "password": password, "confirm_password": password})


def login(client, email, password):
    return post(client, "/login", {"email": email, "password": password})


def make_user(app, email, role, password="Password123!", active=1):
    """Create a user directly in the test database (any role)."""
    with app.app_context():
        db = get_app_db()
        db.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active, created_at)"
            " VALUES (?, ?, ?, ?, ?, '2026-12-04 00:00:00')",
            (f"{role} user", email, generate_password_hash(password), role, active))
        db.commit()


def get_user(app, email):
    with app.app_context():
        return get_app_db().execute(
            "SELECT * FROM users WHERE email = ?", (email,)).fetchone()


def count_users(app, email):
    with app.app_context():
        return get_app_db().execute(
            "SELECT COUNT(*) FROM users WHERE email = ?", (email,)).fetchone()[0]


# --- Registration ---

def test_register_creates_patient_with_hashed_password(client, app):
    r = register(client)
    assert b"Account created" in r.data
    user = get_user(app, "patient@example.com")
    assert user is not None
    assert user["role"] == "patient"
    assert user["password_hash"] != "Patient123!"  # never stored in plain text
    assert check_password_hash(user["password_hash"], "Patient123!")


def test_register_ignores_role_field(client, app):
    # An attacker adds role=administrator to the form; the server must
    # ignore it — registration always creates a Patient.
    r = post(client, "/register", {
        "name": "Pat Patient", "email": "patient@example.com",
        "password": "Patient123!", "confirm_password": "Patient123!",
        "role": "administrator"})
    assert b"Account created" in r.data
    assert get_user(app, "patient@example.com")["role"] == "patient"


def test_register_duplicate_email_rejected(client, app):
    register(client)
    r = register(client)
    assert b"already registered" in r.data
    assert count_users(app, "patient@example.com") == 1


def test_register_password_mismatch_rejected(client, app):
    r = post(client, "/register", {
        "name": "Pat Patient", "email": "patient@example.com",
        "password": "Patient123!", "confirm_password": "Different123!"})
    assert b"do not match" in r.data
    assert get_user(app, "patient@example.com") is None


def test_register_short_password_rejected(client, app):
    r = post(client, "/register", {
        "name": "Pat Patient", "email": "patient@example.com",
        "password": "short", "confirm_password": "short"})
    assert b"at least 8 characters" in r.data
    assert get_user(app, "patient@example.com") is None


# --- Sign-in ---

def test_login_success_goes_to_patient_dashboard(client, app):
    register(client)
    r = login(client, "patient@example.com", "Patient123!")
    assert b"Patient dashboard" in r.data
    assert b"Pat Patient" in r.data and b"patient" in r.data


def test_login_wrong_password_generic_error(client, app):
    register(client)
    r = login(client, "patient@example.com", "WrongPass123")
    assert b"Invalid email or password" in r.data
    assert b"Patient dashboard" not in r.data


def test_login_unknown_email_generic_error(client, app):
    r = login(client, "nobody@example.com", "Whatever123")
    # Same message as a wrong password: the error must not reveal
    # whether the email has an account.
    assert b"Invalid email or password" in r.data


def test_login_inactive_account_rejected(client, app):
    make_user(app, "clinician@example.com", "clinician", active=0)
    r = login(client, "clinician@example.com", "Password123!")
    assert b"Invalid email or password" in r.data


def test_login_replaces_previous_session(client, app):
    register(client, "patient@example.com")
    make_user(app, "clinician@example.com", "clinician")
    login(client, "patient@example.com", "Patient123!")
    r = login(client, "clinician@example.com", "Password123!")
    assert b"Clinician dashboard" in r.data
    assert b"Patient dashboard" not in r.data


def test_inactive_session_blocked(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    with app.app_context():
        db = get_app_db()
        db.execute("UPDATE users SET is_active = 0 WHERE email = ?",
                   ("patient@example.com",))
        db.commit()
    r = client.get("/dashboard/patient", follow_redirects=True)
    assert b"Sign in" in r.data  # sent back to sign-in, not the dashboard


# --- Dashboards and roles ---

def test_dashboard_requires_login(client):
    for path in ("/dashboard", "/dashboard/patient",
                 "/dashboard/clinician", "/dashboard/administrator"):
        r = client.get(path, follow_redirects=False)
        assert r.status_code == 302 and "/login" in r.headers["Location"], path


def test_wrong_role_denied(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    assert client.get("/dashboard/clinician").status_code == 403
    assert client.get("/dashboard/administrator").status_code == 403
    make_user(app, "clinician@example.com", "clinician")
    login(client, "clinician@example.com", "Password123!")
    assert client.get("/dashboard/patient").status_code == 403
    assert client.get("/dashboard/administrator").status_code == 403


def test_clinician_and_admin_dashboards(client, app):
    make_user(app, "clinician@example.com", "clinician")
    r = login(client, "clinician@example.com", "Password123!")
    assert b"Clinician dashboard" in r.data
    make_user(app, "admin@example.com", "administrator")
    r = login(client, "admin@example.com", "Password123!")
    assert b"Administrator dashboard" in r.data


# --- CSRF protection ---

def test_csrf_register_without_token_rejected(client, app):
    r = client.post("/register", data={
        "name": "Pat Patient", "email": "patient@example.com",
        "password": "Patient123!", "confirm_password": "Patient123!"})
    assert r.status_code == 400
    assert get_user(app, "patient@example.com") is None


def test_csrf_login_without_token_rejected(client, app):
    register(client)
    r = client.post("/login", data={
        "email": "patient@example.com", "password": "Patient123!"})
    assert r.status_code == 400
    assert client.get("/dashboard/patient").status_code == 302


def test_csrf_logout_without_token_rejected_and_still_signed_in(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = client.post("/logout")
    assert r.status_code == 400
    assert client.get("/dashboard/patient").status_code == 200


# --- Sign-out ---

def test_logout_clears_session(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    assert client.get("/dashboard/patient").status_code == 200
    # The sign-out token comes from a page showing the sign-out form.
    token = csrf_token(client, "/dashboard")
    r = client.post("/logout", data={"csrf_token": token}, follow_redirects=True)
    assert b"You have signed out" in r.data
    assert client.get("/dashboard/patient").status_code == 302


# --- Rate limiting ---

def test_rate_limit_blocks_after_five_failed_logins(client, app):
    token = csrf_token(client, "/login")
    for _ in range(5):
        r = client.post("/login", data={
            "email": "ratelimit@example.com", "password": "WrongPass123",
            "csrf_token": token})
        assert r.status_code == 200  # generic error page, still allowed
    r = client.post("/login", data={
        "email": "ratelimit@example.com", "password": "WrongPass123",
        "csrf_token": token})
    assert r.status_code == 429
    assert b"Too many" in r.data


# --- Configuration: SECRET_KEY from the environment ---

def test_secret_key_comes_from_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("SECRET_KEY", "env-secret-xyz")
    app = create_app({
        "TESTING": True,
        "ENCRYPTION_KEY": Fernet.generate_key().decode(),
        "INSTANCE_PATH": str(tmp_path),
    })
    assert app.config["SECRET_KEY"] == "env-secret-xyz"


def test_missing_secret_key_refuses_to_start(monkeypatch, tmp_path):
    monkeypatch.delenv("SECRET_KEY", raising=False)
    monkeypatch.chdir(tmp_path)  # no .env file here to load one from
    with pytest.raises(RuntimeError, match="SECRET_KEY is not set"):
        create_app({
            "ENCRYPTION_KEY": Fernet.generate_key().decode(),
            "INSTANCE_PATH": str(tmp_path),
        })


# --- CLI staff accounts ---

def test_cli_create_admin(app, client):
    runner = app.test_cli_runner()
    result = runner.invoke(args=[
        "create-admin", "--email", "admin@example.com",
        "--name", "Alex Admin"], input="Admin123!\nAdmin123!\n")
    assert result.exit_code == 0, result.output
    assert "Administrator account created" in result.output
    user = get_user(app, "admin@example.com")
    assert user["role"] == "administrator"
    r = login(client, "admin@example.com", "Admin123!")
    assert b"Administrator dashboard" in r.data


def test_cli_create_clinician(app, client):
    runner = app.test_cli_runner()
    result = runner.invoke(args=[
        "create-clinician", "--email", "clinician@example.com",
        "--name", "Casey Clinician"], input="Clinician123!\nClinician123!\n")
    assert result.exit_code == 0, result.output
    assert get_user(app, "clinician@example.com")["role"] == "clinician"
    r = login(client, "clinician@example.com", "Clinician123!")
    assert b"Clinician dashboard" in r.data
