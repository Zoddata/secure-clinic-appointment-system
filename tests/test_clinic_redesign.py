from clinic_app.db import get_app_db
from test_stage6 import (app, client, create_user, csrf_token, get_appointments,
                         login, register, setup_confirmed)


def test_fictional_profile_drives_patient_request_and_admin_queue(client, app):
    clinician = create_user(app, "Dr Maya Shah", "maya.shah@clinic.example",
                            "DemoPass123!", "clinician")
    assert b"photos/maya.webp" in client.get("/").data
    assert b"maya.shah@clinic.example" not in client.get("/").data
    register(client)
    login(client, "patient@example.com", "Patient123!")
    path = f"/appointments/new?preferred_clinician_id={clinician}"
    assert f'value="{clinician}" selected'.encode() in client.get(path).data
    data = {"appointment_type": "General", "reason": "Fictional routine check-up",
            "csrf_token": csrf_token(client, path), "preferred_clinician_id": clinician}
    result = client.post(path, data=data, follow_redirects=True)
    assert b"Preferred clinician:" in result.data
    row = get_appointments(app)[0]
    assert row["preferred_clinician_id"] == clinician
    assert row["clinician_id"] is None
    assert row["status"] == "Requested"
    assert b"Fictional routine check-up" not in result.data
    create_user(app, "Reception", "reception@example.com", "Reception123!", "administrator")
    login(client, "reception@example.com", "Reception123!")
    page = client.get("/dashboard/administrator").data
    assert b"Preferred clinician:" in page and b"Dr Maya Shah" in page
    assert b"Fictional routine check-up" not in page


def test_patient_cannot_select_inactive_clinician(client, app):
    clinician = create_user(app, "Inactive doctor", "inactive@example.com",
                            "DemoPass123!", "clinician", active=0)
    register(client)
    login(client, "patient@example.com", "Patient123!")
    path = "/appointments/new"
    response = client.post(path, data={"appointment_type": "General",
        "reason": "Fictional routine check-up",
        "csrf_token": csrf_token(client, path), "preferred_clinician_id": clinician})
    assert b"Choose an active clinician" in response.data
    assert not get_appointments(app)


def test_admin_can_find_last_of_one_hundred_patient_requests(client, app):
    create_user(app, "Reception", "reception@example.com", "Reception123!", "administrator")
    with app.app_context():
        db = get_app_db()
        for n in range(1, 101):
            patient = db.execute(
                "INSERT INTO users(name, email, password_hash, created_at) VALUES (?, ?, ?, ?)",
                (f"Queue Patient {n:03}", f"queue{n}@example.com", "unused", "2026-12-05 09:00:00"),
            ).lastrowid
            db.execute(
                "INSERT INTO appointments(patient_id, appointment_type, reason_encrypted,"
                " status, created_at, updated_at) VALUES (?, 'General', ?, 'Requested', ?, ?)",
                (patient, b"demo", "2026-12-05 09:00:00", "2026-12-05 09:00:00"),
            )
        db.commit()
    login(client, "reception@example.com", "Reception123!")
    path = "/dashboard/administrator"
    page = client.get(path).data
    assert b"Page 1 of 9" in page and b"Queue Patient 012" in page
    assert b"Queue Patient 013" not in page and b"Queue Patient 100" not in page
    last_page = client.get(path + "?requested_page=9").data
    assert b"Page 9 of 9" in last_page and b"Queue Patient 100" in last_page
    filtered = client.get(path + "?q=Patient+100&filter_day=2026-12-05").data
    assert b"Queue Patient 100" in filtered and b"Queue Patient 001" not in filtered


def test_role_scoped_archive_remains_reachable(client, app):
    appointment, clinician, _ = setup_confirmed(client, app)
    with app.app_context():
        db = get_app_db()
        db.execute("UPDATE appointments SET status = 'Completed', archived_at = ? WHERE id = ?",
                   ("2026-12-05 12:00:00", appointment))
        db.commit()
    assert b"Pat Patient" in client.get("/appointments/archive").data
    login(client, "clinician@example.com", "Clinician123!")
    archived = client.get("/appointments/archive").data
    assert f'/clinician/appointments/{appointment}'.encode() in archived
    login(client, "patient@example.com", "Patient123!")
    assert b"General" in client.get("/appointments/archive").data
    register(client, "second@example.com")
    login(client, "second@example.com", "Patient123!")
    assert b"General" not in client.get("/appointments/archive").data
