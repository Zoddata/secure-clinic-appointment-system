"""Stage 4 tests: preferred times, migration, admin scheduling.

Dates are in 2027 so they are always in the future relative to the
test run, and they pin down the London rules:
- 2027-06-15 14:30 London is BST (UTC+1) -> stored 13:30 UTC.
- 2027-01-15 14:30 London is GMT (UTC+0) -> stored 14:30 UTC.
- 2027-03-28 01:30 never happens (clocks go forward that Sunday).
- 2027-10-31 01:30 happens twice (clocks go back that Sunday).
"""
import os
import re
import sqlite3

import pytest
from werkzeug.security import generate_password_hash

from clinic_app import create_app
from clinic_app.crypto import decrypt_text, make_fernet
from clinic_app.db import init_databases

REASON = "Sore knee for two weeks, worse in the morning"
SECRET = "not-a-real-secret-key-for-tests-only-0000000000"
FERNET_KEY = None  # generated per app fixture (never hard-coded)


def _fernet_key():
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def make_app(tmp_path, *, secret=SECRET, fernet_key=None):
    fernet_key = fernet_key or _fernet_key()
    app = create_app({"TESTING": True,
                      "SECRET_KEY": secret,
                      "ENCRYPTION_KEY": fernet_key,
                      "INSTANCE_PATH": str(tmp_path)})
    app.extensions["fernet_key_for_tests"] = fernet_key
    return app


@pytest.fixture
def app(tmp_path):
    app = make_app(tmp_path)
    init_databases(app)
    return app


@pytest.fixture
def client(app):
    return app.test_client()


def csrf_token(client, path):
    html = client.get(path).data.decode()
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    if match is None:
        # Signed-in users are redirected off /login and /register,
        # so take the token from the dashboard's sign-out form.
        html = client.get("/dashboard", follow_redirects=True).data.decode()
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    return match.group(1)


def register(client, email="patient@example.com"):
    token = csrf_token(client, "/register")
    client.post("/register", data={
        "name": "Pat Patient", "email": email,
        "password": "Patient123!", "confirm_password": "Patient123!",
        "csrf_token": token}, follow_redirects=True)


def login(client, email, password):
    # While signed out the token comes from /login. While signed in
    # (e.g. switching from patient to admin in one test) /login
    # redirects to the dashboard, so take the token from the
    # signed-in dashboard's sign-out form instead.
    html = client.get("/login").data.decode()
    match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    if match is None:
        html = client.get("/dashboard", follow_redirects=True).data.decode()
        match = re.search(r'name="csrf_token" value="([^"]+)"', html)
    token = match.group(1)
    client.post("/login", data={
        "email": email, "password": password,
        "csrf_token": token}, follow_redirects=True)


def create_user(app, name, email, password, role, active=1):
    with app.app_context():
        from clinic_app.db import get_app_db
        db = get_app_db()
        db.execute(
            "INSERT INTO users (name, email, password_hash, role,"
            " is_active, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (name, email, generate_password_hash(password), role, active,
             "2026-12-01 00:00:00"))
        db.commit()
        return db.execute(
            "SELECT id FROM users WHERE email = ?", (email,)).fetchone()["id"]


def request_appointment(client, preferred="", appt_type="General"):
    token = csrf_token(client, "/appointments/new")
    return client.post("/appointments/new", data={
        "appointment_type": appt_type, "reason": REASON,
        "preferred_at": preferred, "csrf_token": token},
        follow_redirects=True)


def get_appointments(app):
    with app.app_context():
        from clinic_app.db import get_app_db
        return get_app_db().execute(
            "SELECT * FROM appointments ORDER BY id").fetchall()


def get_audit(app):
    with app.app_context():
        from clinic_app.db import get_audit_db
        return get_audit_db().execute(
            "SELECT * FROM audit_events ORDER BY id").fetchall()


def setup_patient_clinician_admin(app, client):
    """One patient (signed in), one active clinician, one admin."""
    register(client)
    login(client, "patient@example.com", "Patient123!")
    clinician_id = create_user(
        app, "Dr Clinician", "clinician@example.com", "Clinician123!",
        "clinician")
    admin_id = create_user(
        app, "Ada Admin", "admin@example.com", "Admin123!", "administrator")
    return clinician_id, admin_id


def confirm_as_admin(client, app, appt_id, clinician_id, when):
    login(client, "admin@example.com", "Admin123!")
    token = csrf_token(client, "/dashboard/administrator")
    return client.post(
        f"/admin/appointments/{appt_id}/confirm", data={
            "clinician_id": str(clinician_id), "scheduled_at": when,
            "csrf_token": token}, follow_redirects=True)


# --- Preferred time on request ---------------------------------------

def test_request_with_preferred_summer_time_converts_to_utc(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, preferred="2027-06-15T14:30")
    assert b"appointment request has been submitted" in r.data
    rows = get_appointments(app)
    assert len(rows) == 1
    # 14:30 BST is 13:30 UTC.
    assert rows[0]["preferred_at"] == "2027-06-15 13:30:00"
    assert rows[0]["status"] == "Requested"
    assert rows[0]["scheduled_at"] is None
    assert rows[0]["clinician_id"] is None


def test_request_with_preferred_winter_time_converts_to_utc(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    request_appointment(client, preferred="2027-01-15T14:30")
    assert get_appointments(app)[0]["preferred_at"] == "2027-01-15 14:30:00"


def test_request_without_preferred_time(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, preferred="")
    assert b"appointment request has been submitted" in r.data
    assert get_appointments(app)[0]["preferred_at"] is None


def test_past_preferred_time_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, preferred="2020-01-01T10:00")
    assert b"Choose a future date and time." in r.data
    assert len(get_appointments(app)) == 0


def test_invalid_preferred_time_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, preferred="not-a-date")
    assert b"Enter a valid date and time." in r.data
    assert len(get_appointments(app)) == 0


def test_nonexistent_preferred_time_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, preferred="2027-03-28T01:30")
    assert b"does not exist because the clocks go forward" in r.data
    assert len(get_appointments(app)) == 0


def test_ambiguous_preferred_time_rejected(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    r = request_appointment(client, preferred="2027-10-31T01:30")
    assert b"happens twice because the clocks go back" in r.data
    assert len(get_appointments(app)) == 0


def test_preferred_value_kept_on_validation_error(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    token = csrf_token(client, "/appointments/new")
    r = client.post("/appointments/new", data={
        "appointment_type": "General", "reason": "too short",
        "preferred_at": "2027-06-15T14:30", "csrf_token": token})
    assert b"Reason must be 10" in r.data
    assert b'value="2027-06-15T14:30"' in r.data
    assert len(get_appointments(app)) == 0


# --- Migration of a Stage 3 database ---------------------------------

def test_migration_adds_preferred_at_and_keeps_stage3_data(tmp_path):
    """Build a Stage 3 database by hand (no preferred_at column),
    insert a request, then run init_databases: the column appears,
    the old row and its encrypted reason survive, and new requests
    can carry a preference."""
    app = make_app(tmp_path)
    os.makedirs(app.instance_path, exist_ok=True)
    path = os.path.join(app.instance_path, "clinic.db")
    conn = sqlite3.connect(path)
    # Start from the app's fresh schema, then rebuild the two tables
    # exactly as Stage 3 created them (no preferred_at column).
    conn.execute("DROP TABLE IF EXISTS appointments")
    conn.execute("DROP TABLE IF EXISTS clinical_notes")
    conn.execute("DROP TABLE IF EXISTS users")
    conn.execute(
        "CREATE TABLE users (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,"
        " password_hash TEXT NOT NULL, role TEXT NOT NULL DEFAULT"
        " 'patient', is_active INTEGER NOT NULL DEFAULT 1,"
        " created_at TEXT NOT NULL)")
    conn.execute(
        "CREATE TABLE appointments (id INTEGER PRIMARY KEY AUTOINCREMENT,"
        " patient_id INTEGER NOT NULL, clinician_id INTEGER,"
        " appointment_type TEXT NOT NULL, reason_encrypted BLOB NOT NULL,"
        " status TEXT NOT NULL DEFAULT 'Requested',"
        " created_at TEXT NOT NULL, updated_at TEXT NOT NULL,"
        " scheduled_at TEXT, archived_at TEXT)")
    fernet = make_fernet(app.extensions["fernet_key_for_tests"])
    from clinic_app.crypto import encrypt_text
    conn.execute(
        "INSERT INTO users (name, email, password_hash, role, is_active,"
        " created_at) VALUES ('Pat Patient', 'patient@example.com',"
        " 'x', 'patient', 1, '2026-12-01 00:00:00')")
    conn.execute(
        "INSERT INTO appointments (patient_id, appointment_type,"
        " reason_encrypted, status, created_at, updated_at) VALUES"
        " (1, 'General', ?, 'Requested', '2026-12-01 00:00:00',"
        " '2026-12-01 00:00:00')", (encrypt_text(fernet, REASON),))
    conn.commit()
    conn.close()
    init_databases(app)  # runs the migration
    init_databases(app)  # repeatable: second run changes nothing
    with app.app_context():
        from clinic_app.db import get_app_db
        db = get_app_db()
        row = db.execute("SELECT * FROM appointments").fetchone()
        assert row["preferred_at"] is None
        assert decrypt_text(fernet, row["reason_encrypted"]) == REASON
        assert row["status"] == "Requested"
    # The migrated database now accepts a preferred time.
    client = app.test_client()
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    r = request_appointment(client, preferred="2027-06-15T14:30")
    assert b"appointment request has been submitted" in r.data


# --- Administrator confirmation --------------------------------------

def test_admin_confirms_at_preferred_time(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    r = confirm_as_admin(client, app, appt_id, clinician_id,
                         "2027-06-15T14:30")
    assert b"Appointment confirmed with Dr Clinician." in r.data
    row = get_appointments(app)[0]
    assert row["status"] == "Confirmed"
    assert row["clinician_id"] == clinician_id
    assert row["scheduled_at"] == "2027-06-15 13:30:00"
    assert row["preferred_at"] == "2027-06-15 13:30:00"
    assert row["updated_at"] >= row["created_at"]
    events = get_audit(app)
    assert [e["action"] for e in events] == [
        "APPOINTMENT_CREATED", "APPOINTMENT_CONFIRMED"]
    assert REASON not in str([dict(e) for e in events])


def test_admin_confirms_at_different_time(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, appt_id, clinician_id, "2027-06-16T10:00")
    row = get_appointments(app)[0]
    assert row["status"] == "Confirmed"
    assert row["scheduled_at"] == "2027-06-16 09:00:00"
    assert row["preferred_at"] == "2027-06-15 13:30:00"


def test_admin_confirm_without_preferred_time(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="")
    appt_id = get_appointments(app)[0]["id"]
    r = confirm_as_admin(client, app, appt_id, clinician_id,
                         "2027-06-16T10:00")
    assert b"Appointment confirmed" in r.data
    assert get_appointments(app)[0]["scheduled_at"] == "2027-06-16 09:00:00"


def test_confirm_rejects_inactive_clinician(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    with app.app_context():
        from clinic_app.db import get_app_db
        db = get_app_db()
        db.execute("UPDATE users SET is_active = 0 WHERE id = ?",
                   (clinician_id,))
        db.commit()
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    r = confirm_as_admin(client, app, appt_id, clinician_id,
                         "2027-06-15T14:30")
    assert b"Choose an active clinician." in r.data
    assert get_appointments(app)[0]["status"] == "Requested"


def test_confirm_rejects_unknown_clinician(client, app):
    setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    r = confirm_as_admin(client, app, appt_id, 9999, "2027-06-15T14:30")
    assert b"Choose an active clinician." in r.data
    assert get_appointments(app)[0]["status"] == "Requested"


def test_confirm_rejects_past_time(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    r = confirm_as_admin(client, app, appt_id, clinician_id,
                         "2020-01-01T10:00")
    assert b"Choose a future date and time." in r.data
    assert get_appointments(app)[0]["status"] == "Requested"


def test_confirm_rejects_duplicate_slot(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    first = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, first, clinician_id, "2027-06-15T14:30")
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    request_appointment(client, preferred="2027-06-15T14:30")
    second = get_appointments(app)[1]["id"]
    r = confirm_as_admin(client, app, second, clinician_id,
                         "2027-06-15T14:30")
    assert b"already has an appointment at that time" in r.data
    rows = get_appointments(app)
    assert rows[0]["status"] == "Confirmed"
    assert rows[1]["status"] == "Requested"


def test_confirm_same_time_different_clinician_ok(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    clinician2 = create_user(app, "Dr Second", "clinician2@example.com",
                             "Clinician123!", "clinician")
    request_appointment(client, preferred="2027-06-15T14:30")
    first = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, first, clinician_id, "2027-06-15T14:30")
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    request_appointment(client, preferred="2027-06-15T14:30")
    second = get_appointments(app)[1]["id"]
    r = confirm_as_admin(client, app, second, clinician2, "2027-06-15T14:30")
    assert b"Appointment confirmed with Dr Second." in r.data
    assert get_appointments(app)[1]["status"] == "Confirmed"


def test_confirm_rejects_stale_cancelled_request(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    token = csrf_token(client, "/dashboard/patient")
    client.post(f"/appointments/{appt_id}/cancel",
                data={"csrf_token": token}, follow_redirects=True)
    assert get_appointments(app)[0]["status"] == "Cancelled"
    r = confirm_as_admin(client, app, appt_id, clinician_id,
                         "2027-06-15T14:30")
    assert b"can no longer be confirmed" in r.data
    assert get_appointments(app)[0]["status"] == "Cancelled"


def test_confirm_twice_second_rejected(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, appt_id, clinician_id, "2027-06-15T14:30")
    r = confirm_as_admin(client, app, appt_id, clinician_id,
                         "2027-06-16T10:00")
    assert b"can no longer be confirmed" in r.data
    assert get_appointments(app)[0]["scheduled_at"] == "2027-06-15 13:30:00"


def test_confirm_requires_admin_role(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    # Still signed in as the patient.
    token = csrf_token(client, "/dashboard/patient")
    r = client.post(f"/admin/appointments/{appt_id}/confirm", data={
        "clinician_id": str(clinician_id), "scheduled_at": "2027-06-15T14:30",
        "csrf_token": token})
    assert r.status_code == 403
    # And as a clinician.
    login(client, "clinician@example.com", "Clinician123!")
    token = csrf_token(client, "/dashboard/clinician")
    r = client.post(f"/admin/appointments/{appt_id}/confirm", data={
        "clinician_id": str(clinician_id), "scheduled_at": "2027-06-15T14:30",
        "csrf_token": token})
    assert r.status_code == 403
    assert get_appointments(app)[0]["status"] == "Requested"


def test_confirm_requires_login(client, app):
    # CSRF is checked before the view runs, so a token is needed even
    # to reach the sign-in redirect — take one from the sign-in page.
    token = csrf_token(client, "/login")
    r = client.post("/admin/appointments/1/confirm", data={
        "clinician_id": "1", "scheduled_at": "2027-06-15T14:30",
        "csrf_token": token})
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_confirm_requires_csrf_token(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    login(client, "admin@example.com", "Admin123!")
    r = client.post(f"/admin/appointments/{appt_id}/confirm", data={
        "clinician_id": str(clinician_id),
        "scheduled_at": "2027-06-15T14:30"})
    assert r.status_code == 400
    assert get_appointments(app)[0]["status"] == "Requested"


def test_confirm_audit_failure_rolls_back(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    # Break the audit table the same way the Stage 3 tests do.
    with app.app_context():
        from clinic_app.db import get_audit_db
        get_audit_db().execute("DROP TABLE audit_events")
        get_audit_db().commit()
    login(client, "admin@example.com", "Admin123!")
    token = csrf_token(client, "/dashboard/administrator")
    r = client.post(f"/admin/appointments/{appt_id}/confirm", data={
        "clinician_id": str(clinician_id), "scheduled_at": "2027-06-15T14:30",
        "csrf_token": token}, follow_redirects=True)
    assert b"could not be recorded" in r.data
    row = get_appointments(app)[0]
    assert row["status"] == "Requested"
    assert row["clinician_id"] is None
    assert row["scheduled_at"] is None


# --- Dashboards ------------------------------------------------------

def test_patient_sees_confirmed_time_and_preferred_while_pending(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    r = client.get("/dashboard/patient")
    assert b"Preferred time:" in r.data
    assert b"15 Jun 2027, 14:30" in r.data
    assert b"Confirmed time:" not in r.data
    confirm_as_admin(client, app, appt_id, clinician_id, "2027-06-16T10:00")
    login(client, "patient@example.com", "Patient123!")
    r = client.get("/dashboard/patient")
    assert b"Confirmed time:" in r.data
    assert b"16 Jun 2027, 10:00" in r.data
    assert b"Preferred time:" not in r.data


def test_only_assigned_clinician_sees_appointment(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    clinician2 = create_user(app, "Dr Second", "clinician2@example.com",
                             "Clinician123!", "clinician")
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, appt_id, clinician_id, "2027-06-15T14:30")
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get("/dashboard/clinician")
    assert b"Pat Patient" in r.data
    assert b"15 Jun 2027, 14:30" in r.data
    login(client, "clinician2@example.com", "Clinician123!")
    r = client.get("/dashboard/clinician")
    assert b"Pat Patient" not in r.data
    assert b"no confirmed appointments" in r.data


def test_admin_queue_shows_preference_and_excludes_reason(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    login(client, "admin@example.com", "Admin123!")
    r = client.get("/dashboard/administrator")
    assert b"Pat Patient" in r.data
    assert b"15 Jun 2027, 14:30" in r.data
    assert b"Dr Clinician" in r.data  # clinician list in the form
    # The private reason must not appear anywhere on the admin page.
    assert b"Sore knee" not in r.data
    assert b"worse in the morning" not in r.data


def test_admin_dashboard_shows_confirmed_list_after_confirm(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, appt_id, clinician_id, "2027-06-15T14:30")
    login(client, "admin@example.com", "Admin123!")
    r = client.get("/dashboard/administrator")
    assert b"No requested appointments waiting." in r.data
    assert b"Dr Clinician" in r.data
    assert b"15 Jun 2027, 14:30" in r.data


def test_requested_queue_excludes_cancelled(client, app):
    setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    token = csrf_token(client, "/dashboard/patient")
    client.post(f"/appointments/{appt_id}/cancel",
                data={"csrf_token": token}, follow_redirects=True)
    login(client, "admin@example.com", "Admin123!")
    r = client.get("/dashboard/administrator")
    assert b"No requested appointments waiting." in r.data
    # The cancelled request has left the queue; it now sits in the
    # Closed section (Stage 6), still visible as Cancelled.
    assert b"Closed appointments" in r.data
    assert b"Cancelled" in r.data


# --- Booking timetable -------------------------------------------------

def _slots_url(appt_id, clinician_id, date):
    return (f"/dashboard/administrator?slots_for={appt_id}"
            f"&clinician_id={clinician_id}&date={date}")


def _show_slots(client, appt_id, clinician_id, date):
    login(client, "admin@example.com", "Admin123!")
    return client.get(_slots_url(appt_id, clinician_id, date))


def test_timetable_shows_16_slots_9_to_430(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    r = _show_slots(client, appt_id, clinician_id, "2027-06-15")
    assert r.status_code == 200
    for label in ["09:00", "09:30", "12:00", "16:00", "16:30"]:
        assert label.encode() in r.data
    assert b"17:00" not in r.data  # 5 pm is closing, not a start time
    assert r.data.count(b"slot-btn") == 16
    assert b"Preferred" in r.data  # 14:30 matches the patient's preference


def test_timetable_marks_booked_slot_and_keeps_it_for_others(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    clinician2 = create_user(app, "Dr Second", "clinician2@example.com",
                             "Clinician123!", "clinician")
    request_appointment(client, preferred="2027-06-15T14:30")
    first = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, first, clinician_id, "2027-06-15T14:30")
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    request_appointment(client, preferred="2027-06-15T14:30")
    second = get_appointments(app)[1]["id"]
    # Same clinician, same date: 14:30 is Booked (and disabled).
    r = _show_slots(client, second, clinician_id, "2027-06-15")
    assert b"14:30 \xc2\xb7 Booked" in r.data
    assert r.data.count(b"Booked") == 1
    # A different clinician: the same slot is still free.
    r = _show_slots(client, second, clinician2, "2027-06-15")
    assert b"Booked" not in r.data
    assert b"14:30 \xc2\xb7 Preferred" in r.data


def test_timetable_preferred_outside_hours_has_no_preferred_slot(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T18:00")
    appt_id = get_appointments(app)[0]["id"]
    r = _show_slots(client, appt_id, clinician_id, "2027-06-15")
    assert b"18:00" in r.data  # the suggestion is still visible as text
    assert b"Preferred" not in r.data  # but no slot carries the label
    assert r.data.count(b"slot-btn") == 16


def test_timetable_preferred_on_booked_slot_not_marked_preferred(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    first = get_appointments(app)[0]["id"]
    confirm_as_admin(client, app, first, clinician_id, "2027-06-15T14:30")
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    request_appointment(client, preferred="2027-06-15T14:30")
    second = get_appointments(app)[1]["id"]
    r = _show_slots(client, second, clinician_id, "2027-06-15")
    assert b"14:30 \xc2\xb7 Booked" in r.data
    assert b"Preferred" not in r.data
    # The admin can still confirm a different slot for this patient.
    r = confirm_as_admin(client, app, second, clinician_id,
                         "2027-06-15T15:00")
    assert b"Appointment confirmed" in r.data


def test_confirm_rejects_slot_outside_clinic_hours(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    for bad_time in ["2027-06-15T08:30", "2027-06-15T17:00",
                     "2027-06-15T18:00"]:
        r = confirm_as_admin(client, app, appt_id, clinician_id, bad_time)
        assert b"between 9:00 am and 4:30 pm" in r.data
        assert get_appointments(app)[0]["status"] == "Requested"


def test_confirm_rejects_slot_off_the_half_hour(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    for bad_time in ["2027-06-15T14:15", "2027-06-15T14:45",
                     "2027-06-15T09:05"]:
        r = confirm_as_admin(client, app, appt_id, clinician_id, bad_time)
        assert b"on the hour or half hour" in r.data
        assert get_appointments(app)[0]["status"] == "Requested"


def test_slot_becoming_booked_before_confirm_is_rejected(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    first = get_appointments(app)[0]["id"]
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    request_appointment(client, preferred="2027-06-15T14:30")
    second = get_appointments(app)[1]["id"]
    # The admin opens the timetable for the second request: 14:30
    # looks free at that moment.
    r = _show_slots(client, second, clinician_id, "2027-06-15")
    assert b"14:30 \xc2\xb7 Preferred" in r.data
    # Meanwhile the first request is confirmed into that slot.
    confirm_as_admin(client, app, first, clinician_id, "2027-06-15T14:30")
    # The admin's now-stale confirmation of the second request fails.
    r = confirm_as_admin(client, app, second, clinician_id,
                         "2027-06-15T14:30")
    assert b"already has an appointment at that time" in r.data
    assert get_appointments(app)[1]["status"] == "Requested"


def test_past_slots_disabled_for_today():
    """Unit test with a pinned "now": midday London, same date."""
    from datetime import date, datetime
    from zoneinfo import ZoneInfo
    from clinic_app.slots import day_slots
    from clinic_app.db import _connect
    import tempfile, os
    tmp = tempfile.mkdtemp()
    conn = _connect(os.path.join(tmp, "clinic.db"))
    conn.execute(
        "CREATE TABLE appointments (id INTEGER PRIMARY KEY,"
        " clinician_id INTEGER, scheduled_at TEXT, status TEXT,"
        " archived_at TEXT)")
    now = datetime(2027, 6, 15, 12, 0, tzinfo=ZoneInfo("Europe/London"))
    slots = day_slots(conn, 1, date(2027, 6, 15), now=now)
    by_label = {s["label"]: s["status"] for s in slots}
    assert by_label["09:00"] == "past"
    assert by_label["11:30"] == "past"
    assert by_label["12:00"] == "past"  # a slot starting now is not free
    assert by_label["12:30"] == "available"
    assert by_label["16:30"] == "available"
    assert len(slots) == 16


def test_timetable_rejects_past_date(client, app):
    clinician_id, _ = setup_patient_clinician_admin(app, client)
    request_appointment(client, preferred="2027-06-15T14:30")
    appt_id = get_appointments(app)[0]["id"]
    r = _show_slots(client, appt_id, clinician_id, "2020-01-01")
    assert b"Choose today or a future date." in r.data
    assert b"slot-btn" not in r.data
