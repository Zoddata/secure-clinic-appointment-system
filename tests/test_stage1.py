"""Stage 1 tests — pytest, isolated temporary databases.

Run from clinic/:  venv/bin/python -m pytest -q
These tests use a fresh app with databases in a temp folder, so they
never touch the real instance/clinic.db or instance/audit.db.
"""
import os
import sqlite3

import pytest
from cryptography.fernet import Fernet

from clinic_app import create_app
from clinic_app import constants as C
from clinic_app.crypto import decrypt_text, encrypt_text, make_fernet


@pytest.fixture()
def app(tmp_path):
    test_config = {
        "TESTING": True,
        "SECRET_KEY": "test-secret",
        "ENCRYPTION_KEY": Fernet.generate_key().decode(),
        # Isolate both databases in the temp folder (see create_app).
        "INSTANCE_PATH": str(tmp_path),
    }
    return create_app(test_config)


@pytest.fixture()
def client(app):
    return app.test_client()


def _tables(db_path):
    conn = sqlite3.connect(db_path)
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' "
        "AND name NOT LIKE 'sqlite_%' ORDER BY name"
    ).fetchall()
    conn.close()
    return {r[0] for r in rows}


def test_home_page_loads(client):
    r = client.get("/")
    assert r.status_code == 200
    assert b"Secure Clinic" in r.data


def test_health_check(client):
    r = client.get("/health")
    assert r.status_code == 200
    # Stage number moves with the project; Stage 1 asserted stage 1.
    assert r.get_json() == {"status": "ok", "stage": 6}


def test_app_database_has_all_tables(app):
    tables = _tables(os.path.join(app.instance_path, "clinic.db"))
    assert {"users", "appointments", "clinical_notes"} <= tables


def test_audit_database_is_separate(app):
    tables = _tables(os.path.join(app.instance_path, "audit.db"))
    assert tables == {"audit_events"}
    # The audit file must not contain application tables.
    assert "appointments" not in tables


def test_workflow_constants_are_consistent():
    # Every allowed transition must go to a real status, and no status
    # may transition out of a finished state (Completed / Cancelled).
    for current, targets in C.ALLOWED_TRANSITIONS.items():
        assert current in C.STATUSES
        assert targets <= set(C.STATUSES)
    assert C.ALLOWED_TRANSITIONS[C.STATUS_COMPLETED] == set()
    assert C.ALLOWED_TRANSITIONS[C.STATUS_CANCELLED] == set()
    assert set(C.APPOINTMENT_TYPES) == {
        "General", "Prescription", "Mental Health", "Referral", "Other",
    }


def test_encryption_round_trip_and_tamper_detection():
    fernet = make_fernet(Fernet.generate_key().decode())
    token = encrypt_text(fernet, "sore knee for two weeks")
    assert token != b"sore knee for two weeks"  # stored bytes are not plaintext
    assert decrypt_text(fernet, token) == "sore knee for two weeks"
    with pytest.raises(ValueError):
        decrypt_text(fernet, token[:-4] + b"xxxx")  # altered bytes must fail


def test_missing_encryption_key_raises_clear_error():
    with pytest.raises(ValueError, match="CLINIC_ENCRYPTION_KEY is not set"):
        make_fernet("")
