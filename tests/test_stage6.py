"""Stage 6 tests: account management, admin cancellation, archiving,
audit history.

Staff accounts are created through the admin web form here (the CLI
commands already covered that path in Stage 2). Every POST action
is checked for role, CSRF and audit recording.
"""
import re

import pytest
from werkzeug.security import generate_password_hash

from clinic_app import create_app
from clinic_app.db import init_databases

REASON = "Sore knee for two weeks, worse in the morning"
NOTE = "Knee flexion limited to 90 degrees; advised rest and review"
SECRET = "not-a-real-secret-key-for-tests-only-0000000000"


def _fernet_key():
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def make_app(tmp_path):
    return create_app({"TESTING": True,
                       "SECRET_KEY": SECRET,
                       "ENCRYPTION_KEY": _fernet_key(),
                       "INSTANCE_PATH": str(tmp_path)})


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
    token = csrf_token(client, "/login")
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


def get_users(app):
    with app.app_context():
        from clinic_app.db import get_app_db
        return get_app_db().execute(
            "SELECT * FROM users ORDER BY id").fetchall()


def get_user(app, email):
    with app.app_context():
        from clinic_app.db import get_app_db
        return get_app_db().execute(
            "SELECT * FROM users WHERE email = ?", (email,)).fetchone()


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


def setup_admin(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    admin_id = create_user(
        app, "Ada Admin", "admin@example.com", "Admin123!", "administrator")
    login(client, "admin@example.com", "Admin123!")
    return admin_id


def setup_confirmed(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    clinician_id = create_user(
        app, "Dr Clinician", "clinician@example.com", "Clinician123!",
        "clinician")
    admin_id = create_user(
        app, "Ada Admin", "admin@example.com", "Admin123!", "administrator")
    token = csrf_token(client, "/appointments/new")
    client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON,
        "preferred_at": "2027-06-15T14:30",
        "csrf_token": token}, follow_redirects=True)
    appt_id = get_appointments(app)[0]["id"]
    login(client, "admin@example.com", "Admin123!")
    token = csrf_token(client, "/dashboard/administrator")
    client.post(f"/admin/appointments/{appt_id}/confirm", data={
        "clinician_id": str(clinician_id),
        "scheduled_at": "2027-06-15T14:30",
        "csrf_token": token}, follow_redirects=True)
    assert get_appointments(app)[0]["status"] == "Confirmed"
    return appt_id, clinician_id, admin_id


def create_staff(client, name, email, password, role):
    token = csrf_token(client, "/admin/users")
    return client.post("/admin/users", data={
        "name": name, "email": email, "password": password,
        "confirm_password": password, "role": role,
        "csrf_token": token}, follow_redirects=True)


# --- Account management ----------------------------------------------

def test_admin_creates_clinician_and_admin_accounts(client, app):
    setup_admin(client, app)
    r = create_staff(client, "Dr New", "newclinician@example.com",
                     "Clinician123!", "clinician")
    assert b"Staff account created for Dr New." in r.data
    user = get_user(app, "newclinician@example.com")
    assert user["role"] == "clinician" and user["is_active"] == 1
    r = create_staff(client, "Second Admin", "admin2@example.com",
                     "Admin123!", "administrator")
    assert b"Staff account created for Second Admin." in r.data
    assert get_user(app, "admin2@example.com")["role"] == "administrator"
    actions = [e["action"] for e in get_audit(app)]
    assert actions.count("USER_CREATED") == 2
    # The new clinician can sign in.
    login(client, "newclinician@example.com", "Clinician123!")
    r = client.get("/dashboard/clinician")
    assert r.status_code == 200


def test_staff_form_cannot_create_patient_account(client, app):
    setup_admin(client, app)
    token = csrf_token(client, "/admin/users")
    r = client.post("/admin/users", data={
        "name": "Sneaky", "email": "sneaky@example.com",
        "password": "Patient123!", "confirm_password": "Patient123!",
        "role": "patient", "csrf_token": token}, follow_redirects=True)
    assert b"Choose a staff role" in r.data
    assert get_user(app, "sneaky@example.com") is None


def test_staff_creation_validation(client, app):
    setup_admin(client, app)
    # Duplicate email.
    create_staff(client, "Dr Dup", "dup@example.com",
                 "Clinician123!", "clinician")
    r = create_staff(client, "Dr Dup2", "dup@example.com",
                     "Clinician123!", "clinician")
    assert b"already registered" in r.data
    assert len([u for u in get_users(app)
                if u["email"] == "dup@example.com"]) == 1
    # Short password.
    token = csrf_token(client, "/admin/users")
    r = client.post("/admin/users", data={
        "name": "Short", "email": "short@example.com", "password": "abc",
        "confirm_password": "abc", "role": "clinician",
        "csrf_token": token}, follow_redirects=True)
    assert b"at least 8 characters" in r.data
    assert get_user(app, "short@example.com") is None


def test_user_management_requires_admin(client, app):
    setup_confirmed(client, app)
    login(client, "patient@example.com", "Patient123!")
    r = client.get("/admin/users")
    assert r.status_code == 403
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get("/admin/users")
    assert r.status_code == 403
    token = csrf_token(client, "/dashboard/clinician")
    r = client.post("/admin/users", data={
        "name": "X", "email": "x@example.com", "password": "Password123!",
        "confirm_password": "Password123!", "role": "clinician",
        "csrf_token": token})
    assert r.status_code == 403
    assert get_user(app, "x@example.com") is None


def test_deactivate_blocks_sign_in_and_live_session(client, app):
    appt_id, clinician_id, _ = setup_confirmed(client, app)
    clinician_client = app.test_client()
    login(clinician_client, "clinician@example.com", "Clinician123!")
    r = clinician_client.get("/dashboard/clinician")
    assert r.status_code == 200
    # The admin deactivates the clinician.
    token = csrf_token(client, "/dashboard/administrator")
    r = client.post(
        f"/admin/users/{clinician_id}/deactivate",
        data={"csrf_token": token}, follow_redirects=True)
    assert b"Account deactivated." in r.data
    assert get_user(app, "clinician@example.com")["is_active"] == 0
    # The old session is blocked on the very next protected request.
    r = clinician_client.get("/dashboard/clinician")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
    # And a fresh sign-in fails with the generic message.
    fresh = app.test_client()
    token = csrf_token(fresh, "/login")
    r = fresh.post("/login", data={
        "email": "clinician@example.com", "password": "Clinician123!",
        "csrf_token": token}, follow_redirects=True)
    assert b"Invalid email or password." in r.data
    assert "USER_DEACTIVATED" in [e["action"] for e in get_audit(app)]


def test_reactivate_restores_sign_in(client, app):
    _, clinician_id, _ = setup_confirmed(client, app)
    token = csrf_token(client, "/dashboard/administrator")
    client.post(f"/admin/users/{clinician_id}/deactivate",
                data={"csrf_token": token}, follow_redirects=True)
    token = csrf_token(client, "/admin/users")
    r = client.post(f"/admin/users/{clinician_id}/activate",
                    data={"csrf_token": token}, follow_redirects=True)
    assert b"Account activated." in r.data
    assert get_user(app, "clinician@example.com")["is_active"] == 1
    login(client, "clinician@example.com", "Clinician123!")
    assert client.get("/dashboard/clinician").status_code == 200


def test_last_active_admin_cannot_be_deactivated(client, app):
    admin_id = setup_admin(client, app)
    token = csrf_token(client, "/admin/users")
    r = client.post(f"/admin/users/{admin_id}/deactivate",
                    data={"csrf_token": token}, follow_redirects=True)
    assert b"last active administrator" in r.data
    assert get_user(app, "admin@example.com")["is_active"] == 1
    # With a second administrator, deactivating the first works —
    # done while signed in as the second admin (self-deactivation
    # is blocked separately).
    create_staff(client, "Second Admin", "admin2@example.com",
                 "Admin123!", "administrator")
    login(client, "admin2@example.com", "Admin123!")
    token = csrf_token(client, "/admin/users")
    r = client.post(f"/admin/users/{admin_id}/deactivate",
                    data={"csrf_token": token}, follow_redirects=True)
    assert b"Account deactivated." in r.data
    assert get_user(app, "admin@example.com")["is_active"] == 0


def test_self_deactivation_blocked(client, app):
    admin_id = setup_admin(client, app)
    create_staff(client, "Second Admin", "admin2@example.com",
                 "Admin123!", "administrator")
    token = csrf_token(client, "/admin/users")
    r = client.post(f"/admin/users/{admin_id}/deactivate",
                    data={"csrf_token": token}, follow_redirects=True)
    assert b"cannot deactivate your own account" in r.data
    assert get_user(app, "admin@example.com")["is_active"] == 1


def test_user_actions_require_csrf_token(client, app):
    _, clinician_id, _ = setup_confirmed(client, app)
    r = client.post(f"/admin/users/{clinician_id}/deactivate", data={})
    assert r.status_code == 400
    r = client.post("/admin/users", data={
        "name": "X", "email": "x@example.com", "password": "Password123!",
        "confirm_password": "Password123!", "role": "clinician"})
    assert r.status_code == 400
    assert get_user(app, "x@example.com") is None
    assert get_user(app, "clinician@example.com")["is_active"] == 1


def test_deactivate_audit_failure_rolls_back(client, app):
    _, clinician_id, _ = setup_confirmed(client, app)
    with app.app_context():
        from clinic_app.db import get_audit_db
        get_audit_db().execute("DROP TABLE audit_events")
        get_audit_db().commit()
    token = csrf_token(client, "/dashboard/administrator")
    r = client.post(f"/admin/users/{clinician_id}/deactivate",
                    data={"csrf_token": token}, follow_redirects=True)
    assert b"could not be recorded" in r.data
    assert get_user(app, "clinician@example.com")["is_active"] == 1


# --- Administrator cancellation --------------------------------------

def _admin_cancel(client, appt_id):
    token = csrf_token(client, "/dashboard/administrator")
    return client.post(
        f"/admin/appointments/{appt_id}/cancel",
        data={"csrf_token": token}, follow_redirects=True)


def _admin_archive(client, appt_id):
    token = csrf_token(client, "/dashboard/administrator")
    return client.post(
        f"/admin/appointments/{appt_id}/archive",
        data={"csrf_token": token}, follow_redirects=True)


def _complete_as_clinician(client, app, appt_id):
    login(client, "clinician@example.com", "Clinician123!")
    token = csrf_token(client, f"/clinician/appointments/{appt_id}")
    client.post(f"/clinician/appointments/{appt_id}/complete",
                data={"csrf_token": token}, follow_redirects=True)
    assert get_appointments(app)[0]["status"] == "Completed"


def test_admin_cancels_confirmed_appointment(client, app):
    appt_id, clinician_id, _ = setup_confirmed(client, app)
    r = _admin_cancel(client, appt_id)
    assert b"cancelled" in r.data.lower()
    assert b"slot is free again" in r.data
    row = get_appointments(app)[0]
    assert row["status"] == "Cancelled"
    assert "APPOINTMENT_CANCELLED" in [e["action"] for e in get_audit(app)]
    # The patient still sees it in their history, as Cancelled.
    login(client, "patient@example.com", "Patient123!")
    r = client.get("/dashboard/patient")
    assert b"Cancelled" in r.data
    # The clinician no longer sees it as a confirmed appointment.
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get("/dashboard/clinician")
    assert b"Pat Patient" not in r.data


def test_admin_cancel_rejected_when_not_confirmed(client, app):
    register(client)
    login(client, "patient@example.com", "Patient123!")
    create_user(app, "Dr Clinician", "clinician@example.com",
                "Clinician123!", "clinician")
    create_user(app, "Ada Admin", "admin@example.com", "Admin123!",
                "administrator")
    token = csrf_token(client, "/appointments/new")
    client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON,
        "preferred_at": "", "csrf_token": token}, follow_redirects=True)
    appt_id = get_appointments(app)[0]["id"]
    login(client, "admin@example.com", "Admin123!")
    r = _admin_cancel(client, appt_id)
    assert b"cannot be cancelled" in r.data
    assert get_appointments(app)[0]["status"] == "Requested"
    # Cancelling a Confirmed appointment twice: the second fails.
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    token = csrf_token(client, "/appointments/new")
    client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON,
        "preferred_at": "2027-06-15T15:00",
        "csrf_token": token}, follow_redirects=True)
    second = get_appointments(app)[1]["id"]
    login(client, "admin@example.com", "Admin123!")
    token = csrf_token(client, "/dashboard/administrator")
    clinician_id = get_user(app, "clinician@example.com")["id"]
    client.post(f"/admin/appointments/{second}/confirm", data={
        "clinician_id": str(clinician_id),
        "scheduled_at": "2027-06-15T15:00",
        "csrf_token": token}, follow_redirects=True)
    assert get_appointments(app)[1]["status"] == "Confirmed"
    _admin_cancel(client, second)
    r = _admin_cancel(client, second)
    assert b"cannot be cancelled" in r.data
    assert get_appointments(app)[1]["status"] == "Cancelled"


def test_cancelled_slot_becomes_available_again(client, app):
    appt_id, clinician_id, _ = setup_confirmed(client, app)
    _admin_cancel(client, appt_id)
    # A second patient requests the same slot; the admin can confirm it.
    register(client, "patient2@example.com")
    login(client, "patient2@example.com", "Patient123!")
    token = csrf_token(client, "/appointments/new")
    client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON,
        "preferred_at": "2027-06-15T14:30",
        "csrf_token": token}, follow_redirects=True)
    second = get_appointments(app)[1]["id"]
    login(client, "admin@example.com", "Admin123!")
    # The timetable shows the slot free for this clinician again.
    r = client.get(
        f"/dashboard/administrator?slots_for={second}"
        f"&clinician_id={clinician_id}&date=2027-06-15")
    assert b"14:30 \xc2\xb7 Preferred" in r.data
    assert b"Booked" not in r.data
    token = csrf_token(client, "/dashboard/administrator")
    r = client.post(f"/admin/appointments/{second}/confirm", data={
        "clinician_id": str(clinician_id),
        "scheduled_at": "2027-06-15T14:30",
        "csrf_token": token}, follow_redirects=True)
    assert b"Appointment confirmed" in r.data
    assert get_appointments(app)[1]["status"] == "Confirmed"


def test_admin_cancel_requires_admin_and_csrf(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "patient@example.com", "Patient123!")
    token = csrf_token(client, "/dashboard/patient")
    r = client.post(f"/admin/appointments/{appt_id}/cancel",
                    data={"csrf_token": token})
    assert r.status_code == 403
    login(client, "admin@example.com", "Admin123!")
    r = client.post(f"/admin/appointments/{appt_id}/cancel", data={})
    assert r.status_code == 400
    assert get_appointments(app)[0]["status"] == "Confirmed"


# --- Archiving ----------------------------------------------------------

def test_archive_completed_removes_from_worklists_keeps_record(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    _complete_as_clinician(client, app, appt_id)
    login(client, "admin@example.com", "Admin123!")
    r = _admin_archive(client, appt_id)
    assert b"Appointment archived." in r.data
    row = get_appointments(app)[0]
    assert row["status"] == "Completed"
    assert row["archived_at"] is not None
    assert "APPOINTMENT_ARCHIVED" in [e["action"] for e in get_audit(app)]
    # Gone from the patient dashboard, the clinician history and the
    # admin closed list — but the record still exists.
    login(client, "patient@example.com", "Patient123!")
    r = client.get("/dashboard/patient")
    assert b"You have no appointments yet" in r.data
    assert b"General" not in r.data
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get("/dashboard/clinician")
    assert b"Pat Patient" not in r.data
    login(client, "admin@example.com", "Admin123!")
    r = client.get("/dashboard/administrator")
    assert b"No closed appointments to archive." in r.data
    # The assigned clinician can still open the detail page, with
    # the note still readable — access rules are preserved.
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 200
    assert b"archived" in r.data.lower()
    assert b"Sore knee" in r.data


def test_archive_cancelled_works(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    _admin_cancel(client, appt_id)
    r = _admin_archive(client, appt_id)
    assert b"Appointment archived." in r.data
    assert get_appointments(app)[0]["archived_at"] is not None


def test_archive_rejected_for_live_appointments(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    r = _admin_archive(client, appt_id)
    assert b"Only Completed or Cancelled" in r.data
    assert get_appointments(app)[0]["archived_at"] is None
    # Archiving twice: the second attempt fails.
    _complete_as_clinician(client, app, appt_id)
    login(client, "admin@example.com", "Admin123!")
    _admin_archive(client, appt_id)
    r = _admin_archive(client, appt_id)
    assert b"Only Completed or Cancelled" in r.data


def test_archive_requires_admin_and_csrf(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    _complete_as_clinician(client, app, appt_id)
    login(client, "patient@example.com", "Patient123!")
    token = csrf_token(client, "/dashboard/patient")
    r = client.post(f"/admin/appointments/{appt_id}/archive",
                    data={"csrf_token": token})
    assert r.status_code == 403
    login(client, "admin@example.com", "Admin123!")
    r = client.post(f"/admin/appointments/{appt_id}/archive", data={})
    assert r.status_code == 400
    assert get_appointments(app)[0]["archived_at"] is None


# --- Audit history ------------------------------------------------------

def test_audit_page_shows_actor_action_and_time(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    token = csrf_token(client, f"/clinician/appointments/{appt_id}")
    client.post(f"/clinician/appointments/{appt_id}/notes",
                data={"note": NOTE, "csrf_token": token},
                follow_redirects=True)
    login(client, "admin@example.com", "Admin123!")
    r = client.get("/admin/audit")
    assert r.status_code == 200
    assert b"APPOINTMENT_CREATED" in r.data
    assert b"APPOINTMENT_CONFIRMED" in r.data
    assert b"NOTE_CREATED" in r.data
    assert b"Ada Admin" in r.data
    assert b"Pat Patient" in r.data
    # Events are stamped with the time they happened (today), shown
    # in London time.
    from datetime import datetime, timezone
    today = datetime.now(timezone.utc).strftime("%d %b %Y")
    assert today.encode() in r.data
    # Private content never appears on the audit page.
    assert NOTE.encode() not in r.data
    assert b"Sore knee" not in r.data


def test_audit_page_requires_admin(client, app):
    setup_confirmed(client, app)
    login(client, "patient@example.com", "Patient123!")
    assert client.get("/admin/audit").status_code == 403
    login(client, "clinician@example.com", "Clinician123!")
    assert client.get("/admin/audit").status_code == 403
    fresh = app.test_client()
    r = fresh.get("/admin/audit")
    assert r.status_code == 302 and "/login" in r.headers["Location"]
