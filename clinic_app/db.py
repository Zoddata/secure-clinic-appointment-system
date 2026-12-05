"""Database setup: two SQLite files, created by init_databases().

Why two files?
- clinic.db holds the application records (users, appointments, notes).
- audit.db holds only audit_events: who did what, to which record, when.
  Keeping audit data apart makes it easier to back up, retain and review
  separately, and a fault in one file does not take the other with it.

Limits of this separation (be honest about them in the report):
- Both files sit on the same server and are written by the same process,
  so this is NOT tamper-proofing. Anyone with file access to the server
  could alter both. Real tamper-evidence would need append-only storage
  or a separate audit service.
- SQLite cannot enforce a foreign key across two files, so audit_events
  stores actor_id / record_id as plain numbers, not foreign keys.
- A change and its audit row cannot commit in one atomic transaction
  across two files. If the audit write fails, the app must NOT tell the
  user the action succeeded. Stage 3 implements that rule for
  appointment creation and cancellation (see record_audit() below
  and the routes that use it); Stage 6 applies it to the remaining
  actions.

Times: all timestamps are stored as UTC text "YYYY-MM-DD HH:MM:SS".
Scheduled times are stored the same way (UTC) and converted to
Europe/London only when displayed. Storing one timezone avoids the
common bug where the same local time means different moments in
summer and winter.
"""
import os
import sqlite3

from flask import current_app, g

APP_SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    email TEXT UNIQUE NOT NULL,
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'patient',
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS appointments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    patient_id INTEGER NOT NULL REFERENCES users(id),
    clinician_id INTEGER REFERENCES users(id),
    preferred_clinician_id INTEGER REFERENCES users(id),
    appointment_type TEXT NOT NULL,
    reason_encrypted BLOB NOT NULL,
    status TEXT NOT NULL DEFAULT 'Requested',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    scheduled_at TEXT,
    preferred_at TEXT,
    archived_at TEXT
);
CREATE TABLE IF NOT EXISTS clinical_notes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    appointment_id INTEGER NOT NULL REFERENCES appointments(id),
    author_id INTEGER NOT NULL REFERENCES users(id),
    note_encrypted BLOB NOT NULL,
    created_at TEXT NOT NULL
);
-- One confirmed booking per clinician per time. The database itself
-- rejects a duplicate, so two admins confirming the same slot at the
-- same moment cannot both succeed. Archived rows are excluded.
CREATE UNIQUE INDEX IF NOT EXISTS idx_no_double_booking
    ON appointments(clinician_id, scheduled_at)
    WHERE status = 'Confirmed' AND archived_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_appointments_patient
    ON appointments(patient_id, status);
CREATE INDEX IF NOT EXISTS idx_appointments_clinician
    ON appointments(clinician_id, status);
"""

AUDIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS audit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_id INTEGER,
    record_type TEXT NOT NULL,
    record_id INTEGER,
    action TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_audit_actor ON audit_events(actor_id, created_at);
CREATE INDEX IF NOT EXISTS idx_audit_record ON audit_events(record_type, record_id);
"""


def _connect(path):
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _db_path(app, filename):
    return os.path.join(app.instance_path, filename)


def get_app_db():
    """Application database connection, one per request (stored on g)."""
    if "app_db" not in g:
        g.app_db = _connect(_db_path(current_app, current_app.config["APP_DB_FILENAME"]))
    return g.app_db


def get_audit_db():
    """Audit database connection, one per request (stored on g)."""
    if "audit_db" not in g:
        g.audit_db = _connect(_db_path(current_app, current_app.config["AUDIT_DB_FILENAME"]))
    return g.audit_db


def close_databases(_exc=None):
    for key in ("app_db", "audit_db"):
        conn = g.pop(key, None)
        if conn is not None:
            conn.close()


def _migrate_app_db(conn):
    """Repeatable migration for existing databases.

    Fresh databases already get the current schema from APP_SCHEMA.
    An older database (for example, Stage 3) is missing the
    `preferred_at` column, so add it here. ALTER TABLE ... ADD COLUMN
    keeps every existing row — accounts, requests, encrypted reasons —
    and running it again does nothing, because the column then exists.
    """
    columns = [row[1] for row in conn.execute("PRAGMA table_info(appointments)")]
    if "preferred_at" not in columns:
        conn.execute("ALTER TABLE appointments ADD COLUMN preferred_at TEXT")
    if "preferred_clinician_id" not in columns:
        conn.execute("ALTER TABLE appointments ADD COLUMN preferred_clinician_id INTEGER REFERENCES users(id)")


def init_databases(app):
    """Create both database files and tables. Safe to run more than once."""
    os.makedirs(app.instance_path, exist_ok=True)
    app_db = _connect(_db_path(app, app.config["APP_DB_FILENAME"]))
    app_db.executescript(APP_SCHEMA)
    _migrate_app_db(app_db)
    app_db.commit()
    app_db.close()
    audit_db = _connect(_db_path(app, app.config["AUDIT_DB_FILENAME"]))
    audit_db.executescript(AUDIT_SCHEMA)
    audit_db.commit()
    audit_db.close()


def record_audit(actor_id, record_type, record_id, action, created_at):
    """Write one audit event (metadata only) and commit it.

    Only the actor, the affected record, the action name and the time
    are stored — never passwords, appointment reasons or clinical
    notes. Raises sqlite3.Error if the write fails; the caller must
    then undo its own change and tell the user the action did NOT
    complete (see the appointment routes). Returning normally means
    the event really is recorded.
    """
    db = get_audit_db()
    db.execute(
        "INSERT INTO audit_events (actor_id, record_type, record_id,"
        " action, created_at) VALUES (?, ?, ?, ?, ?)",
        (actor_id, record_type, record_id, action, created_at))
    db.commit()
