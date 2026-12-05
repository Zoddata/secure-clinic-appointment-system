"""Stage 3 tests — patient appointment requests and cancellation.

Run from clinic/:  venv/bin/python -m pytest -q
Fresh apps with temporary databases; the real instance/*.db files
are never touched. CSRF protection is ON, so POSTs fetch a token
from a form page first, like a browser does.
"""
import os
import re
import sqlite3

import pytest
from cryptography.fernet import Fernet
from werkzeug.security import generate_password_hash

from clinic_app import create_app
from clinic_app.crypto import decrypt_text
from clinic_app.db import get_app_db

REASON = "Sore knee for two weeks, worse in the morning"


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


def make_user(app, email, role, password="Password123!"):
    with app.app_context():
        db = get_app_db()
        db.execute(
            "INSERT INTO users (name, email, password_hash, role, is_active, created_at)"
            " VALUES (?, ?, ?, ?, 1, '2026-12-05 00:00:00')",
            (f"{role} user", email, generate_password_hash(password), role))
        db.commit()
        return db.execute(
            "SELECT id FROM users WHERE email = ?", (email,)).fetchone()[0]


def request_appointment(client, appt_type="General", reason=REASON):
    return post(client, "/appointments/new", {
        "appointment_type": appt_type, "reason": reason})


def get_appointments(app, patient_id=None):
    with app.app_context():
        db = get_app_db()
        if patient_id is None:
            return db.execute("SELECT * FROM appointments").fetchall()
        return db.execute(
            "SELECT * FROM appointments WHERE patient_id = ?",
            (patient_id,)).fetchall()


def get_audit_events(app):
    conn = sqlite3.connect(os.path.join(app.instance_path, "audit.db"))
    conn.row_factory = sqlite3.Row
    rows = conn.execute("SELECT * FROM audit_events").fetchall()
    conn.close()
    return rows


def set_status(app, appointment_id, status):
    with app.app_context():
        db = get_app_db()
        db.execute("UPDATE appointments SET status = ? WHERE id = ?",
                   (status, appointment_id))
        db.commit()


# --- Request creation ---

def test_request_creates_requested_appointment(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client)
    assert b"appointment request has been submitted" in r.data
    rows = get_appointments(app)
    assert len(rows) == 1
    appt = rows[0]
    assert appt["status"] == "Requested"
    assert appt["appointment_type"] == "General"
    assert appt["clinician_id"] is None
    assert appt["scheduled_at"] is None
    assert appt["created_at"] and appt["updated_at"]
    patient = get_appointments(app, appt["patient_id"])
    assert len(patient) == 1  # ownership: the row belongs to the signer-in


def test_request_reason_encrypted_at_rest(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client, reason=REASON)
    appt = get_appointments(app)[0]
    token = appt["reason_encrypted"]
    assert isinstance(token, bytes)
    assert REASON.encode() not in token  # plaintext is not in the stored bytes
    assert decrypt_text(app.extensions["fernet"], token) == REASON


def test_request_invalid_type_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, appt_type="Surgery")
    assert b"valid appointment type" in r.data
    assert len(get_appointments(app)) == 0


def test_request_empty_reason_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, reason="   ")
    assert b"Reason must be" in r.data
    assert len(get_appointments(app)) == 0


def test_request_short_reason_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, reason="sore knee")
    assert b"Reason must be" in r.data
    assert len(get_appointments(app)) == 0


def test_request_reason_too_long_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, reason="x" * 501)
    assert b"Reason must be" in r.data
    assert len(get_appointments(app)) == 0


def test_refresh_after_submit_does_not_resubmit(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    token = csrf_token(client, "/appointments/new")
    r = client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON,
        "csrf_token": token}, follow_redirects=False)
    assert r.status_code == 302  # redirect to the dashboard (PRG pattern)
    assert "/dashboard/patient" in r.headers["Location"]
    client.get("/dashboard/patient")
    client.get("/dashboard/patient")  # refreshing cannot resubmit the form
    assert len(get_appointments(app)) == 1


# --- Access control ---

def test_request_requires_login(client, app):
    r = client.get("/appointments/new", follow_redirects=False)
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    # CSRF is checked before the view runs, so a token is needed even
    # to reach the sign-in redirect — take one from the sign-in page.
    token = csrf_token(client, "/login")
    r = client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON,
        "csrf_token": token}, follow_redirects=False)
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    assert len(get_appointments(app)) == 0


def test_request_role_restrictions(client, app):
    for role, email in (("clinician", "clinician@example.com"),
                        ("administrator", "admin@example.com")):
        make_user(app, email, role)
        login(client, email, "Password123!")
        assert client.get("/appointments/new").status_code == 403
        token = csrf_token(client, "/dashboard")
        r = client.post("/appointments/new", data={
            "appointment_type": "General", "reason": REASON,
            "csrf_token": token})
        assert r.status_code == 403
        client.post("/logout", data={"csrf_token": token})
    assert len(get_appointments(app)) == 0


def test_request_csrf_without_token_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON})
    assert r.status_code == 400
    assert len(get_appointments(app)) == 0


def test_two_patients_see_only_own_appointments(client, app):
    register(client, "a@example.com")
    login(client, "a@example.com", "Patient123!")
    request_appointment(client, appt_type="General")
    token = csrf_token(client, "/dashboard")
    client.post("/logout", data={"csrf_token": token})
    register(client, "b@example.com")
    login(client, "b@example.com", "Patient123!")
    request_appointment(client, appt_type="Prescription")
    r = client.get("/dashboard/patient")
    assert b"Prescription" in r.data
    assert b"General" not in r.data  # A's appointment is not visible to B


def test_dashboard_empty_state(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = client.get("/dashboard/patient")
    assert b"You have no appointments yet" in r.data


# --- Cancellation ---

def _cancel(client, appointment_id):
    token = csrf_token(client, "/dashboard/patient")
    return client.post(f"/appointments/{appointment_id}/cancel",
                       data={"csrf_token": token}, follow_redirects=True)


def test_cancel_owned_requested_appointment(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client)
    appt_id = get_appointments(app)[0]["id"]
    r = _cancel(client, appt_id)
    assert b"appointment has been cancelled" in r.data
    appt = get_appointments(app)[0]
    assert appt["status"] == "Cancelled"
    # The record stays visible in the patient's history.
    r = client.get("/dashboard/patient")
    assert b"Cancelled" in r.data and b"General" in r.data


def test_cancel_rejected_when_no_longer_requested(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client)
    appt_id = get_appointments(app)[0]["id"]
    set_status(app, appt_id, "Confirmed")  # as if an admin confirmed it
    r = _cancel(client, appt_id)
    assert b"cannot be cancelled" in r.data
    assert get_appointments(app)[0]["status"] == "Confirmed"


def test_cancel_already_cancelled_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client)
    appt_id = get_appointments(app)[0]["id"]
    _cancel(client, appt_id)
    r = _cancel(client, appt_id)
    assert b"cannot be cancelled" in r.data
    assert get_appointments(app)[0]["status"] == "Cancelled"


def test_cancel_other_patient_rejected(client, app):
    register(client, "a@example.com")
    login(client, "a@example.com", "Patient123!")
    request_appointment(client)
    appt_id = get_appointments(app)[0]["id"]
    token = csrf_token(client, "/dashboard")
    client.post("/logout", data={"csrf_token": token})
    register(client, "b@example.com")
    login(client, "b@example.com", "Patient123!")
    r = _cancel(client, appt_id)
    assert b"cannot be cancelled" in r.data
    assert get_appointments(app)[0]["status"] == "Requested"


def test_cancel_csrf_without_token_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client)
    appt_id = get_appointments(app)[0]["id"]
    r = client.post(f"/appointments/{appt_id}/cancel", data={})
    assert r.status_code == 400
    assert get_appointments(app)[0]["status"] == "Requested"


def test_cancel_requires_patient_role(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client)
    appt_id = get_appointments(app)[0]["id"]
    token = csrf_token(client, "/dashboard")
    client.post("/logout", data={"csrf_token": token})
    make_user(app, "clinician@example.com", "clinician")
    login(client, "clinician@example.com", "Password123!")
    assert client.post(f"/appointments/{appt_id}/cancel",
                       data={"csrf_token": csrf_token(client, "/dashboard")}).status_code == 403
    assert get_appointments(app)[0]["status"] == "Requested"


# --- Encryption key problems fail safely ---

def _app_without_key(monkeypatch, tmp_path, invalid=False):
    if invalid:
        monkeypatch.setenv("CLINIC_ENCRYPTION_KEY", "not-a-valid-key")
    else:
        monkeypatch.delenv("CLINIC_ENCRYPTION_KEY", raising=False)
        monkeypatch.chdir(tmp_path)  # no .env file here to load one from
    return create_app({
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "INSTANCE_PATH": str(tmp_path),
    })


def test_missing_encryption_key_fails_safely(monkeypatch, tmp_path):
    app = _app_without_key(monkeypatch, tmp_path)
    client = app.test_client()
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client)
    assert b"encryption is not configured" in r.data
    assert len(get_appointments(app)) == 0  # nothing stored unencrypted


def test_invalid_encryption_key_fails_safely(monkeypatch, tmp_path):
    app = _app_without_key(monkeypatch, tmp_path, invalid=True)
    client = app.test_client()
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client)
    assert b"encryption is not configured" in r.data
    assert len(get_appointments(app)) == 0


# --- Audit events ---

def test_audit_events_exclude_reason(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client, reason=REASON)
    appt = get_appointments(app)[0]
    _cancel(client, appt["id"])
    events = get_audit_events(app)
    assert [e["action"] for e in events] == [
        "APPOINTMENT_CREATED", "APPOINTMENT_CANCELLED"]
    for event in events:
        assert event["record_type"] == "appointment"
        assert event["record_id"] == appt["id"]
        assert REASON not in str(dict(event))  # the reason is never in audit data
    patient_id = get_appointments(app)[0]["patient_id"]
    assert all(e["actor_id"] == patient_id for e in events)


def _break_audit_db(app):
    conn = sqlite3.connect(os.path.join(app.instance_path, "audit.db"))
    conn.execute("DROP TABLE audit_events")
    conn.commit()
    conn.close()


def test_audit_failure_rolls_back_request(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    _break_audit_db(app)
    r = request_appointment(client)
    assert b"could not be recorded" in r.data
    assert b"has been submitted" not in r.data
    assert len(get_appointments(app)) == 0  # no half-recorded request


def test_audit_failure_rolls_back_cancel(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client)
    appt_id = get_appointments(app)[0]["id"]
    _break_audit_db(app)
    r = _cancel(client, appt_id)
    assert b"could not be recorded" in r.data
    assert get_appointments(app)[0]["status"] == "Requested"
