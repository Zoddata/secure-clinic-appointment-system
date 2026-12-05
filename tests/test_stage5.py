"""Stage 5 tests: clinician detail page, private notes, completion.

A confirmed appointment is built the Stage 4 way (patient requests,
admin confirms a timetable slot), then the assigned clinician works
with it. The reason and note used here are distinctive strings, so
a test can tell whether private text leaked onto a page where it
does not belong.
"""
import re

import pytest
from werkzeug.security import generate_password_hash

from clinic_app import create_app
from clinic_app.crypto import decrypt_text
from clinic_app.db import init_databases

REASON = "Sore knee for two weeks, worse in the morning"
NOTE = "Knee flexion limited to 90 degrees; advised rest and review"
SECRET = "not-a-real-secret-key-for-tests-only-0000000000"


def _fernet_key():
    from cryptography.fernet import Fernet
    return Fernet.generate_key().decode()


def make_app(tmp_path, *, fernet_key=None):
    app = create_app({"TESTING": True,
                      "SECRET_KEY": SECRET,
                      "ENCRYPTION_KEY": fernet_key or _fernet_key(),
                      "INSTANCE_PATH": str(tmp_path)})
    app.extensions["fernet_key_for_tests"] = (
        app.config["ENCRYPTION_KEY"])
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


def get_appointments(app):
    with app.app_context():
        from clinic_app.db import get_app_db
        return get_app_db().execute(
            "SELECT * FROM appointments ORDER BY id").fetchall()


def get_notes(app):
    with app.app_context():
        from clinic_app.db import get_app_db
        return get_app_db().execute(
            "SELECT * FROM clinical_notes ORDER BY id").fetchall()


def get_audit(app):
    with app.app_context():
        from clinic_app.db import get_audit_db
        return get_audit_db().execute(
            "SELECT * FROM audit_events ORDER BY id").fetchall()


def setup_confirmed(client, app):
    """Patient requests, admin confirms 14:30 on 15 Jun 2027.

    Returns (appointment_id, clinician_id, admin_id). The patient
    stays signed in at the end unless the caller signs in as
    someone else.
    """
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


def add_note(client, appt_id, note=NOTE):
    token = csrf_token(client, f"/clinician/appointments/{appt_id}")
    return client.post(
        f"/clinician/appointments/{appt_id}/notes",
        data={"note": note, "csrf_token": token}, follow_redirects=True)


def complete(client, appt_id):
    token = csrf_token(client, f"/clinician/appointments/{appt_id}")
    return client.post(
        f"/clinician/appointments/{appt_id}/complete",
        data={"csrf_token": token}, follow_redirects=True)


# --- Detail page: assigned clinician only ----------------------------

def test_assigned_clinician_reads_reason_on_detail_page(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 200
    assert b"Pat Patient" in r.data
    assert b"General" in r.data
    assert b"15 Jun 2027, 14:30" in r.data
    assert b"Confirmed" in r.data
    assert b"Sore knee for two weeks" in r.data
    assert b"No notes yet" in r.data


def test_other_clinician_cannot_open_detail_page(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    create_user(app, "Dr Second", "clinician2@example.com",
                "Clinician123!", "clinician")
    login(client, "clinician2@example.com", "Clinician123!")
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 403
    assert b"Sore knee" not in r.data


def test_patient_and_admin_cannot_open_detail_page(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "patient@example.com", "Patient123!")
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 403
    login(client, "admin@example.com", "Admin123!")
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 403


def test_detail_requires_login(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    fresh = app.test_client()
    r = fresh.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_clinician_dashboard_links_to_detail(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get("/dashboard/clinician")
    assert f"/clinician/appointments/{appt_id}".encode() in r.data
    assert b"Open appointment" in r.data


# --- Private notes ----------------------------------------------------

def test_add_note_encrypted_and_shown_to_assigned_clinician(client, app):
    from clinic_app.crypto import make_fernet
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    r = add_note(client, appt_id)
    assert b"Note saved." in r.data
    assert NOTE.encode() in r.data
    rows = get_notes(app)
    assert len(rows) == 1
    assert rows[0]["appointment_id"] == appt_id
    # Stored bytes are ciphertext, never the plain note.
    assert NOTE.encode() not in rows[0]["note_encrypted"]
    fernet = make_fernet(app.extensions["fernet_key_for_tests"])
    assert decrypt_text(fernet, rows[0]["note_encrypted"]) == NOTE
    # Status is unchanged: adding a note does not complete anything.
    assert get_appointments(app)[0]["status"] == "Confirmed"
    actions = [e["action"] for e in get_audit(app)]
    assert "NOTE_CREATED" in actions
    assert NOTE not in str([dict(e) for e in get_audit(app)])


def test_add_note_rejects_empty_and_too_long(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    r = add_note(client, appt_id, note="   ")
    assert b"Write a note before saving it." in r.data
    r = add_note(client, appt_id, note="x" * 2001)
    assert b"2000 characters or fewer" in r.data
    assert len(get_notes(app)) == 0


def test_add_note_requires_csrf_token(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    r = client.post(f"/clinician/appointments/{appt_id}/notes",
                    data={"note": NOTE})
    assert r.status_code == 400
    assert len(get_notes(app)) == 0


def test_other_clinician_cannot_add_note(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    create_user(app, "Dr Second", "clinician2@example.com",
                "Clinician123!", "clinician")
    login(client, "clinician2@example.com", "Clinician123!")
    r = add_note(client, appt_id)
    assert r.status_code == 403
    assert len(get_notes(app)) == 0


def test_note_without_encryption_key_saves_nothing(monkeypatch, tmp_path):
    # Build a Confirmed appointment with a working key first, then
    # open the same database with an app that has no key: the
    # appointment exists, but its reason cannot be decrypted and no
    # note can be saved. (A keyless app could never have created the
    # appointment in the first place.)
    monkeypatch.delenv("CLINIC_ENCRYPTION_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    app1 = make_app(tmp_path)
    init_databases(app1)
    client1 = app1.test_client()
    appt_id, _, _ = setup_confirmed(client1, app1)
    app = create_app({"TESTING": True, "SECRET_KEY": SECRET,
                      "ENCRYPTION_KEY": "",
                      "INSTANCE_PATH": str(tmp_path)})
    init_databases(app)
    client = app.test_client()
    login(client, "clinician@example.com", "Clinician123!")
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert b"encryption is not configured" in r.data
    assert b"Sore knee" not in r.data
    r = add_note(client, appt_id)
    assert b"encryption is not configured" in r.data
    assert len(get_notes(app)) == 0


# --- Completion --------------------------------------------------------

def test_complete_from_confirmed(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    add_note(client, appt_id)
    r = complete(client, appt_id)
    assert b"marked as completed" in r.data
    row = get_appointments(app)[0]
    assert row["status"] == "Completed"
    assert row["updated_at"] >= row["created_at"]
    actions = [e["action"] for e in get_audit(app)]
    assert actions == ["APPOINTMENT_CREATED", "APPOINTMENT_CONFIRMED",
                       "NOTE_CREATED", "APPOINTMENT_COMPLETED"]
    # The note survives completion and stays readable on the detail page.
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert NOTE.encode() in r.data
    assert b"Completed" in r.data


def test_complete_twice_second_rejected(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    complete(client, appt_id)
    r = complete(client, appt_id)
    assert b"cannot be marked as completed" in r.data
    assert get_appointments(app)[0]["status"] == "Completed"
    actions = [e["action"] for e in get_audit(app)]
    assert actions.count("APPOINTMENT_COMPLETED") == 1


def test_complete_rejected_when_not_confirmed(client, app):
    # A Requested appointment: the clinician is not assigned yet.
    register(client)
    login(client, "patient@example.com", "Patient123!")
    create_user(app, "Dr Clinician", "clinician@example.com",
                "Clinician123!", "clinician")
    token = csrf_token(client, "/appointments/new")
    client.post("/appointments/new", data={
        "appointment_type": "General", "reason": REASON,
        "preferred_at": "", "csrf_token": token}, follow_redirects=True)
    appt_id = get_appointments(app)[0]["id"]
    login(client, "clinician@example.com", "Clinician123!")
    r = complete(client, appt_id)
    assert r.status_code == 403  # not the assigned clinician
    assert get_appointments(app)[0]["status"] == "Requested"


def test_completed_detail_page_hides_note_and_complete_forms(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    complete(client, appt_id)
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert b"Add a private note" not in r.data
    assert b"Mark as Completed" not in r.data
    assert b"Notes can only be added while it is Confirmed" in r.data


def test_complete_requires_csrf_token(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    r = client.post(f"/clinician/appointments/{appt_id}/complete", data={})
    assert r.status_code == 400
    assert get_appointments(app)[0]["status"] == "Confirmed"


def test_other_clinician_cannot_complete(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    create_user(app, "Dr Second", "clinician2@example.com",
                "Clinician123!", "clinician")
    login(client, "clinician2@example.com", "Clinician123!")
    r = complete(client, appt_id)
    assert r.status_code == 403
    assert get_appointments(app)[0]["status"] == "Confirmed"


def test_note_after_completion_rejected(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    complete(client, appt_id)
    r = add_note(client, appt_id)
    assert b"only be added while the appointment is Confirmed" in r.data
    assert len(get_notes(app)) == 0


def test_completed_appointment_stays_in_clinician_history(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    complete(client, appt_id)
    r = client.get("/dashboard/clinician")
    assert b"Completed consultations" in r.data
    assert b"Pat Patient" in r.data
    assert f"/clinician/appointments/{appt_id}".encode() in r.data
    # And it is no longer listed under confirmed appointments.
    assert r.data.count(b"Pat Patient") == 1


# --- Patient and admin visibility --------------------------------------

def test_patient_sees_completed_status_but_no_note_or_reason(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    add_note(client, appt_id)
    complete(client, appt_id)
    login(client, "patient@example.com", "Patient123!")
    r = client.get("/dashboard/patient")
    assert b"Completed" in r.data
    assert NOTE.encode() not in r.data
    assert b"flexion limited" not in r.data
    assert b"Sore knee" not in r.data
    # The patient has no route to the detail page at all.
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 403


def test_admin_cannot_read_note(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    add_note(client, appt_id)
    login(client, "admin@example.com", "Admin123!")
    r = client.get("/dashboard/administrator")
    assert NOTE.encode() not in r.data
    assert b"flexion limited" not in r.data
    assert b"Sore knee" not in r.data
    r = client.get(f"/clinician/appointments/{appt_id}")
    assert r.status_code == 403


# --- Audit failure handling --------------------------------------------

def _drop_audit_table(app):
    with app.app_context():
        from clinic_app.db import get_audit_db
        get_audit_db().execute("DROP TABLE audit_events")
        get_audit_db().commit()


def test_note_audit_failure_rolls_back(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    _drop_audit_table(app)
    r = add_note(client, appt_id)
    assert b"could not be recorded" in r.data
    assert len(get_notes(app)) == 0


def test_complete_audit_failure_rolls_back(client, app):
    appt_id, _, _ = setup_confirmed(client, app)
    login(client, "clinician@example.com", "Clinician123!")
    _drop_audit_table(app)
    r = complete(client, appt_id)
    assert b"could not be recorded" in r.data
    assert get_appointments(app)[0]["status"] == "Confirmed"
