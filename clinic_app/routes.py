"""Routes: Stage 1 home/health, Stage 2 auth, Stage 3 appointments.

Beginner notes:
- Every form that changes data (register, login, logout, request,
  cancel) is a POST and carries a CSRF token ({{ csrf_token() }} in
  the template). Flask-WTF rejects the request with 400 if the token
  is missing.
- Registration sets role='patient' in this code. The form has no role
  field, and even if someone adds one by editing the page in their
  browser, this code never reads it — so public registration can
  never create a clinician or administrator.
- Sign-in uses one generic error message for every failure (unknown
  email, inactive account, wrong password). Saying which one failed
  would tell an attacker which emails have accounts.
- session.clear() is called before a new sign-in (old session data
  cannot carry over) and again at sign-out.
- Appointment reasons are encrypted with Fernet before their first
  database write (see request_appointment). The patient dashboard
  never selects clinical notes, so notes cannot leak into the
  patient interface. The administrator scheduling view never selects
  the encrypted reason either.
- Audit rule: a business change is only confirmed to the user after
  its audit event is written. If the audit write fails, the change
  is rolled back and the user is told it did not complete.
- Clinician detail pages check assignment before loading or
  decrypting anything: the appointment row is fetched with
  clinician_id in the WHERE clause, and a miss is a 403, so a
  guessed URL cannot reach another clinician's patient, reason or
  notes. Notes are encrypted with Fernet before their first
  database write, exactly like reasons.
- Double-booking: the database unique index on (clinician,
  scheduled time) for Confirmed appointments is the final guard.
  The confirm route catches its IntegrityError, so two admins
  confirming the same slot at the same moment cannot both succeed.
  The app has no appointment duration yet, so the check covers
  matching start times only.
"""
import sqlite3
from datetime import datetime, timezone

from flask import (Blueprint, abort, current_app, flash, jsonify,
                   redirect, render_template, request, session, url_for)
from werkzeug.security import check_password_hash, generate_password_hash

from .auth import (current_user, get_user_by_email, limiter, login_rate_key,
                   login_required, role_required, valid_email)
from .constants import (APPOINTMENT_TYPES, ROLE_ADMIN, ROLE_CLINICIAN,
                        ROLE_PATIENT, STATUS_CANCELLED, STATUS_COMPLETED,
                        STATUS_CONFIRMED, STATUS_REQUESTED)
from .crypto import decrypt_text, encrypt_text
from .db import get_app_db, record_audit
from .directory import clinicians_for_patients
from .slots import day_slots, parse_slot_date, slot_error_for_utc
from .timefmt import parse_london_datetime, utc_to_date
from .worklists import admin_worklists

bp = Blueprint("main", __name__)

# A "short reason": long enough to be useful, short enough to stay a
# reason rather than a medical history. Enforced on the server.
REASON_MIN_LENGTH = 10
REASON_MAX_LENGTH = 500


def _now():
    """Current UTC time as text, matching how the database stores times."""
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@bp.route("/")
def index():
    return render_template("index.html", clinicians=clinicians_for_patients(get_app_db(), include_demo=True))


@bp.route("/health")
def health():
    # Plain JSON check used by the Stage 1 verification steps and tests.
    return jsonify({"status": "ok", "stage": 6})


@bp.route("/register", methods=["GET", "POST"])
def register():
    # Signed-in users are sent to their dashboard for GET, but a POST
    # is still processed: signing in as someone else must replace the
    # old session (session.clear() below), not keep it.
    if request.method == "GET" and current_user():
        return redirect(url_for("main.dashboard"))
    name = ""
    email = ""
    if request.method == "POST":
        name = request.form.get("name", "").strip()[:100]
        email = request.form.get("email", "").strip().lower()[:120]
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        if not (name and email and password and confirm):
            flash("All fields are required.")
        elif not valid_email(email):
            flash("Enter a valid email address.")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.")
        elif password != confirm:
            flash("Passwords do not match.")
        elif get_user_by_email(email):
            flash("That email is already registered.")
        else:
            db = get_app_db()
            db.execute(
                "INSERT INTO users (name, email, password_hash, role,"
                " is_active, created_at) VALUES (?, ?, ?, 'patient', 1, ?)",
                (name, email, generate_password_hash(password), _now()))
            db.commit()
            flash("Account created. Please sign in.")
            return redirect(url_for("main.login"))
    return render_template("register.html", name=name, email=email)


@bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per 5 minutes", key_func=login_rate_key, methods=["POST"])
def login():
    # Signed-in users are sent to their dashboard for GET, but a POST
    # is still processed so a new sign-in replaces the old session.
    if request.method == "GET" and current_user():
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()[:120]
        password = request.form.get("password", "")
        user = get_user_by_email(email)
        # One generic message for every failure — see the module note.
        if user and user["is_active"] and check_password_hash(
                user["password_hash"], password):
            session.clear()  # drop any previous session before signing in
            session["user_id"] = user["id"]
            session.permanent = True  # 30-minute expiry (see config.py)
            return redirect(url_for("main.dashboard"))
        flash("Invalid email or password.")
    return render_template("login.html")


@bp.route("/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    flash("You have signed out.")
    return redirect(url_for("main.login"))


@bp.route("/dashboard")
@login_required
def dashboard():
    """Send each role to its own dashboard."""
    user = current_user()
    if user["role"] == ROLE_PATIENT:
        return redirect(url_for("main.patient_dashboard"))
    if user["role"] == ROLE_CLINICIAN:
        return redirect(url_for("main.clinician_dashboard"))
    return redirect(url_for("main.admin_dashboard"))


@bp.route("/dashboard/patient")
@login_required
@role_required(ROLE_PATIENT)
def patient_dashboard():
    user = current_user()
    # Only this patient's rows, newest first. The query selects
    # appointment columns only — clinical notes are never selected
    # here, so they cannot leak into the patient interface.
    appointments = get_app_db().execute(
        "SELECT a.id, a.appointment_type, a.status, a.created_at, a.scheduled_at,"
        " a.preferred_at, c.name AS clinician_name, p.name AS preferred_clinician"
        " FROM appointments a LEFT JOIN users c ON c.id = a.clinician_id"
        " LEFT JOIN users p ON p.id = a.preferred_clinician_id"
        " WHERE a.patient_id = ? AND a.archived_at IS NULL"
        " ORDER BY a.created_at DESC, a.id DESC",
        (user["id"],)).fetchall()
    return render_template("dashboard_patient.html", user=user,
                           appointments=appointments,
                           next_visit=min((a for a in appointments
                                           if a["status"] == STATUS_CONFIRMED
                                           and a["scheduled_at"] and a["scheduled_at"] >= _now()),
                                          key=lambda a: a["scheduled_at"], default=None))


@bp.route("/appointments/new", methods=["GET", "POST"])
@login_required
@role_required(ROLE_PATIENT)
def request_appointment():
    clinicians = clinicians_for_patients(get_app_db())
    selected_clinician = (
        request.form if request.method == "POST" else request.args
    ).get("preferred_clinician_id", "")
    active_ids = {str(clinician["id"]) for clinician in clinicians}
    profile_context = dict(clinicians=clinicians, selected_clinician=selected_clinician)
    appointment_type = ""
    reason = ""
    preferred_raw = ""
    if request.method == "POST":
        appointment_type = request.form.get("appointment_type", "")
        reason = request.form.get("reason", "").strip()
        preferred_raw = request.form.get("preferred_at", "").strip()
        fernet = current_app.extensions.get("fernet")
        # Parse the optional preferred time first so its error can be
        # shown together with the other validation errors.
        preferred_utc = None
        preferred_error = None
        try:
            preferred_utc = parse_london_datetime(preferred_raw)
        except ValueError as exc:
            preferred_error = str(exc)
        if appointment_type not in APPOINTMENT_TYPES:
            flash("Choose a valid appointment type.")
        elif not (REASON_MIN_LENGTH <= len(reason) <= REASON_MAX_LENGTH):
            flash(f"Reason must be {REASON_MIN_LENGTH}–{REASON_MAX_LENGTH} characters.")
        elif selected_clinician and selected_clinician not in active_ids:
            flash("Choose an active clinician or select No preference.")
        elif preferred_error:
            flash(preferred_error)
        elif fernet is None:
            # Fail safely: never store a reason unencrypted, and never
            # pretend the request was recorded. The fix is in .env —
            # see the README (CLINIC_ENCRYPTION_KEY).
            flash("Appointments cannot be recorded right now because "
                  "encryption is not configured. Please tell the clinic "
                  "administrator to set CLINIC_ENCRYPTION_KEY in .env.")
        else:
            user = current_user()
            now = _now()
            db = get_app_db()
            # Patient id comes from the signed-in session, status is
            # set here on the server, and clinician / scheduled time
            # stay empty until an administrator assigns them. The
            # preference is stored separately (preferred_at), in UTC.
            cur = db.execute(
                "INSERT INTO appointments (patient_id, clinician_id,"
                " appointment_type, reason_encrypted, status, created_at,"
                " updated_at, scheduled_at, preferred_at, preferred_clinician_id, archived_at)"
                " VALUES (?, NULL, ?, ?, 'Requested', ?, ?, NULL, ?, ?, NULL)",
                (user["id"], appointment_type,
                 encrypt_text(fernet, reason), now, now, preferred_utc,
                 selected_clinician or None))
            appointment_id = cur.lastrowid
            try:
                record_audit(user["id"], "appointment", appointment_id,
                             "APPOINTMENT_CREATED", now)
                db.commit()
            except Exception:
                # Audit failed (or the commit failed): undo the insert
                # so nothing is half-recorded, and do NOT report success.
                db.rollback()
                flash("Your request could not be recorded. Please try again.")
                return render_template(
                    "request_appointment.html", types=APPOINTMENT_TYPES,
                    appointment_type=appointment_type, reason=reason,
                    preferred_at=preferred_raw, **profile_context)
            flash("Your appointment request has been submitted.")
            # Redirect (not a re-render): refreshing the dashboard
            # afterwards cannot submit the form a second time.
            return redirect(url_for("main.patient_dashboard"))
    return render_template("request_appointment.html", types=APPOINTMENT_TYPES,
                           appointment_type=appointment_type, reason=reason,
                           preferred_at=preferred_raw, **profile_context)


@bp.route("/appointments/<int:appointment_id>/cancel", methods=["POST"])
@login_required
@role_required(ROLE_PATIENT)
def cancel_appointment(appointment_id):
    user = current_user()
    now = _now()
    db = get_app_db()
    # One atomic UPDATE: ownership AND status are checked by the
    # database itself, in the same statement that changes the row.
    # If the appointment belongs to someone else, or another change
    # already moved it out of Requested, no row matches and nothing
    # is overwritten. The cancelled record stays visible in history.
    cur = db.execute(
        "UPDATE appointments SET status = ?, updated_at = ?"
        " WHERE id = ? AND patient_id = ? AND status = ?"
        " AND archived_at IS NULL",
        (STATUS_CANCELLED, now, appointment_id, user["id"], STATUS_REQUESTED))
    if cur.rowcount != 1:
        db.rollback()
        flash("That appointment cannot be cancelled.")
        return redirect(url_for("main.patient_dashboard"))
    try:
        record_audit(user["id"], "appointment", appointment_id,
                     "APPOINTMENT_CANCELLED", now)
        db.commit()
    except Exception:
        # Audit failed: undo the status change, do not report success.
        db.rollback()
        flash("The cancellation could not be recorded. Please try again.")
    else:
        flash("Your appointment has been cancelled.")
    return redirect(url_for("main.patient_dashboard"))


@bp.route("/dashboard/clinician")
@login_required
@role_required(ROLE_CLINICIAN)
def clinician_dashboard():
    user = current_user()
    # Only this clinician's Confirmed appointments. Other clinicians'
    # appointments are excluded in the query itself, not just hidden.
    # The reason is not selected here; reading it arrives with the
    # appointment detail page in Stage 5.
    appointments = get_app_db().execute(
        "SELECT a.id, a.appointment_type, a.status, a.scheduled_at,"
        " u.name AS patient_name FROM appointments a"
        " JOIN users u ON u.id = a.patient_id"
        " WHERE a.clinician_id = ? AND a.status = 'Confirmed'"
        " AND a.archived_at IS NULL ORDER BY a.scheduled_at, a.id",
        (user["id"],)).fetchall()
    # Completed consultations stay accessible so the clinician can
    # still read their notes afterwards. Same ownership rule.
    completed = get_app_db().execute(
        "SELECT a.id, a.appointment_type, a.status, a.scheduled_at,"
        " u.name AS patient_name FROM appointments a"
        " JOIN users u ON u.id = a.patient_id"
        " WHERE a.clinician_id = ? AND a.status = 'Completed'"
        " AND a.archived_at IS NULL ORDER BY a.scheduled_at DESC, a.id DESC",
        (user["id"],)).fetchall()
    return render_template("dashboard_clinician.html", user=user,
                           appointments=appointments, completed=completed,
                           today=utc_to_date(_now()))


def _assigned_appointment(appointment_id, user):
    """The appointment row, but only if this clinician is assigned.

    Returns None when the appointment does not exist or belongs to
    another clinician. Archived appointments are still openable:
    archiving removes a record from worklists, it does not delete
    it or change who may read it. Every clinician route uses this
    check before loading or decrypting anything private, so a
    guessed URL cannot reach another clinician's patient.
    """
    return get_app_db().execute(
        "SELECT a.*, u.name AS patient_name FROM appointments a"
        " JOIN users u ON u.id = a.patient_id"
        " WHERE a.id = ? AND a.clinician_id = ?",
        (appointment_id, user["id"])).fetchone()


@bp.route("/clinician/appointments/<int:appointment_id>")
@login_required
@role_required(ROLE_CLINICIAN)
def clinician_appointment_detail(appointment_id):
    user = current_user()
    appt = _assigned_appointment(appointment_id, user)
    if appt is None:
        abort(403)
    fernet = current_app.extensions.get("fernet")
    reason = None
    reason_error = None
    if fernet is None:
        reason_error = ("The appointment reason cannot be shown because "
                        "encryption is not configured.")
    else:
        try:
            reason = decrypt_text(fernet, appt["reason_encrypted"])
        except ValueError:
            reason_error = ("The appointment reason could not be "
                            "decrypted.")
    notes = []
    if fernet is not None:
        for row in get_app_db().execute(
                "SELECT note_encrypted, created_at FROM clinical_notes"
                " WHERE appointment_id = ? ORDER BY created_at, id",
                (appointment_id,)).fetchall():
            try:
                notes.append({"text": decrypt_text(fernet, row["note_encrypted"]),
                              "created_at": row["created_at"]})
            except ValueError:
                notes.append({"text": "[This note could not be decrypted.]",
                              "created_at": row["created_at"]})
    return render_template("appointment_detail.html", user=user, appt=appt,
                           reason=reason, reason_error=reason_error,
                           notes=notes)


# A clinical note: long enough to be useful, short enough to stay a
# note. Enforced on the server.
NOTE_MAX_LENGTH = 2000


@bp.route("/clinician/appointments/<int:appointment_id>/notes",
          methods=["POST"])
@login_required
@role_required(ROLE_CLINICIAN)
def add_clinical_note(appointment_id):
    user = current_user()
    appt = _assigned_appointment(appointment_id, user)
    if appt is None:
        abort(403)
    note = request.form.get("note", "").strip()
    fernet = current_app.extensions.get("fernet")
    if appt["status"] != STATUS_CONFIRMED:
        flash("Notes can only be added while the appointment is Confirmed.")
    elif not note:
        flash("Write a note before saving it.")
    elif len(note) > NOTE_MAX_LENGTH:
        flash(f"Notes must be {NOTE_MAX_LENGTH} characters or fewer.")
    elif fernet is None:
        # Fail safely: never store a note unencrypted, and never
        # pretend it was saved.
        flash("Notes cannot be saved right now because encryption is "
              "not configured. Please tell the clinic administrator "
              "to set CLINIC_ENCRYPTION_KEY in .env.")
    else:
        now = _now()
        db = get_app_db()
        try:
            encrypted = encrypt_text(fernet, note)
        except Exception:
            flash("The note could not be encrypted. Nothing was saved.")
            return redirect(url_for("main.clinician_appointment_detail",
                                    appointment_id=appointment_id))
        db.execute(
            "INSERT INTO clinical_notes (appointment_id, author_id,"
            " note_encrypted, created_at) VALUES (?, ?, ?, ?)",
            (appointment_id, user["id"], encrypted, now))
        try:
            record_audit(user["id"], "clinical_note", appointment_id,
                         "NOTE_CREATED", now)
            db.commit()
        except Exception:
            # Audit failed: undo the note, do not report success.
            db.rollback()
            flash("The note could not be recorded. Please try again.")
        else:
            flash("Note saved.")
    return redirect(url_for("main.clinician_appointment_detail",
                            appointment_id=appointment_id))


@bp.route("/clinician/appointments/<int:appointment_id>/complete",
          methods=["POST"])
@login_required
@role_required(ROLE_CLINICIAN)
def complete_appointment(appointment_id):
    user = current_user()
    # Assignment is checked first (403 when this is not the
    # clinician's appointment); the atomic UPDATE below then checks
    # the status, so a stale or duplicate submission still cannot
    # overwrite a change.
    if _assigned_appointment(appointment_id, user) is None:
        abort(403)
    now = _now()
    db = get_app_db()
    # One atomic UPDATE: assignment AND status are checked by the
    # database itself, in the same statement that changes the row.
    # A stale form, a duplicate click, or another clinician's
    # submission matches no row, so a change already made cannot be
    # overwritten. The last-modified timestamp moves with the status.
    cur = db.execute(
        "UPDATE appointments SET status = ?, updated_at = ?"
        " WHERE id = ? AND clinician_id = ? AND status = ?"
        " AND archived_at IS NULL",
        (STATUS_COMPLETED, now, appointment_id, user["id"],
         STATUS_CONFIRMED))
    if cur.rowcount != 1:
        db.rollback()
        flash("That appointment cannot be marked as completed.")
        return redirect(url_for("main.clinician_dashboard"))
    try:
        record_audit(user["id"], "appointment", appointment_id,
                     "APPOINTMENT_COMPLETED", now)
        db.commit()
    except Exception:
        # Audit failed: undo the status change, do not report success.
        db.rollback()
        flash("The completion could not be recorded. Please try again.")
    else:
        flash("Appointment marked as completed.")
    return redirect(url_for("main.clinician_dashboard"))


@bp.route("/dashboard/administrator")
@login_required
@role_required(ROLE_ADMIN)
def admin_dashboard():
    # Requested queue for scheduling. The query selects only the
    # fields scheduling needs — patient name, type, submission and
    # preferred times. The encrypted reason and clinical notes are
    # never selected, so they cannot reach this page at all.
    db = get_app_db()
    lists = admin_worklists(db, request.args, _now())
    clinicians = db.execute(
        "SELECT id, name FROM users WHERE role = 'clinician'"
        " AND is_active = 1 ORDER BY name").fetchall()
    # Timetable for one requested appointment: ?slots_for=<id>
    # &clinician_id=<id>&date=<YYYY-MM-DD>. Only that card shows
    # the slot grid; anything invalid just shows the plain queue
    # with a message.
    slots = None
    slots_appointment_id = request.args.get("slots_for", "").strip()
    slots_clinician_id = request.args.get("clinician_id", "").strip()
    slots_date = request.args.get("date", "").strip()
    if slots_appointment_id and slots_clinician_id and slots_date:
        try:
            day = parse_slot_date(slots_date)
        except ValueError as exc:
            flash(str(exc))
        else:
            clinician = db.execute(
                "SELECT id, name FROM users WHERE id = ?"
                " AND role = 'clinician' AND is_active = 1",
                (slots_clinician_id,)).fetchone()
            appt = db.execute(
                "SELECT id, preferred_at FROM appointments"
                " WHERE id = ? AND status = 'Requested'"
                " AND archived_at IS NULL",
                (slots_appointment_id,)).fetchone()
            if clinician is None:
                flash("Choose an active clinician.")
            elif appt is None:
                flash("That appointment can no longer be scheduled.")
            else:
                slots = day_slots(db, clinician["id"], day,
                                  appt["preferred_at"])
    return render_template("dashboard_administrator.html",
                           user=current_user(), clinicians=clinicians, **lists,
                           slots=slots,
                           slots_appointment_id=slots_appointment_id,
                           slots_clinician_id=slots_clinician_id,
                           slots_date=slots_date)


def _return_to_admin_queue(section):
    """Preserve the operator's filters without accepting a redirect URL."""
    names = ("q", "filter_day", "filter_clinician", section + "_page")
    filters = {name: request.form[name] for name in names if request.form.get(name)}
    return redirect(url_for("main.admin_dashboard", _anchor=section, **filters))


@bp.route("/admin/appointments/<int:appointment_id>/confirm", methods=["POST"])
@login_required
@role_required(ROLE_ADMIN)
def confirm_appointment(appointment_id):
    user = current_user()
    clinician_id = request.form.get("clinician_id", "").strip()
    scheduled_raw = request.form.get("scheduled_at", "").strip()
    try:
        scheduled_utc = parse_london_datetime(scheduled_raw)
    except ValueError as exc:
        flash(str(exc))
        return _return_to_admin_queue("requested")
    if not scheduled_utc:
        flash("Enter the appointment date and time.")
        return _return_to_admin_queue("requested")
    db = get_app_db()
    # The clinician must exist, be a clinician, and be active.
    clinician = db.execute(
        "SELECT id, name FROM users WHERE id = ? AND role = 'clinician'"
        " AND is_active = 1", (clinician_id,)).fetchone()
    if clinician is None:
        flash("Choose an active clinician.")
        return _return_to_admin_queue("requested")
    # Clinic hours and 30-minute boundaries, checked on the server
    # even though the timetable only offers valid slots — a form
    # edited in the browser must not be able to book 14:15 or 8:30.
    slot_error = slot_error_for_utc(scheduled_utc)
    if slot_error:
        flash(slot_error)
        return _return_to_admin_queue("requested")
    # Availability right now: the slot may have been booked since
    # the admin opened the timetable. The unique index below is
    # still the final guard for two submissions at the same moment.
    taken = db.execute(
        "SELECT id FROM appointments WHERE clinician_id = ?"
        " AND scheduled_at = ? AND status = 'Confirmed'"
        " AND archived_at IS NULL",
        (clinician["id"], scheduled_utc)).fetchone()
    if taken is not None:
        flash("That clinician already has an appointment at that time.")
        return _return_to_admin_queue("requested")
    now = _now()
    try:
        # One atomic UPDATE: clinician, time and status change
        # together, and only if the appointment is still Requested.
        # A cancelled or already-confirmed appointment matches no
        # row, so a stale form cannot overwrite a newer state.
        cur = db.execute(
            "UPDATE appointments SET clinician_id = ?, scheduled_at = ?,"
            " status = ?, updated_at = ? WHERE id = ? AND status = ?"
            " AND archived_at IS NULL",
            (clinician["id"], scheduled_utc, STATUS_CONFIRMED, now,
             appointment_id, STATUS_REQUESTED))
    except sqlite3.IntegrityError:
        # The unique index rejected the booking: this clinician
        # already has a Confirmed appointment at that start time.
        db.rollback()
        flash("That clinician already has an appointment at that time.")
        return _return_to_admin_queue("requested")
    if cur.rowcount != 1:
        db.rollback()
        flash("That appointment can no longer be confirmed.")
        return _return_to_admin_queue("requested")
    try:
        record_audit(user["id"], "appointment", appointment_id,
                     "APPOINTMENT_CONFIRMED", now)
        db.commit()
    except Exception:
        # Audit failed: undo the confirmation, do not report success.
        db.rollback()
        flash("The confirmation could not be recorded. Please try again.")
    else:
        flash(f"Appointment confirmed with {clinician['name']}.")
    return _return_to_admin_queue("requested")


# --- Stage 6: account management, admin cancellation, archiving,
# audit history -------------------------------------------------------

@bp.route("/admin/users", methods=["GET", "POST"])
@login_required
@role_required(ROLE_ADMIN)
def admin_users():
    user = current_user()
    db = get_app_db()
    if request.method == "POST":
        # Create a staff account (clinician or administrator only).
        # Public registration is the only way to create a patient
        # account, and it sets the role on the server — this form
        # can never create a patient, even if edited in the browser.
        name = request.form.get("name", "").strip()[:100]
        email = request.form.get("email", "").strip().lower()[:120]
        password = request.form.get("password", "")
        confirm = request.form.get("confirm_password", "")
        role = request.form.get("role", "")
        if not (name and email and password and confirm):
            flash("All fields are required.")
        elif not valid_email(email):
            flash("Enter a valid email address.")
        elif role not in (ROLE_CLINICIAN, ROLE_ADMIN):
            flash("Choose a staff role: clinician or administrator.")
        elif len(password) < 8:
            flash("Password must be at least 8 characters.")
        elif password != confirm:
            flash("Passwords do not match.")
        elif get_user_by_email(email):
            flash("That email is already registered.")
        else:
            now = _now()
            cur = db.execute(
                "INSERT INTO users (name, email, password_hash, role,"
                " is_active, created_at) VALUES (?, ?, ?, ?, 1, ?)",
                (name, email, generate_password_hash(password), role, now))
            new_id = cur.lastrowid
            try:
                record_audit(user["id"], "user", new_id,
                             "USER_CREATED", now)
                db.commit()
            except Exception:
                db.rollback()
                flash("The account could not be recorded. Please try again.")
            else:
                flash(f"Staff account created for {name}.")
        return redirect(url_for("main.admin_users"))
    users = db.execute(
        "SELECT id, name, email, role, is_active, created_at FROM users"
        " ORDER BY role, name").fetchall()
    return render_template("admin_users.html", user=user, users=users)


def _set_user_active(user, target_id, active):
    """Activate (1) or deactivate (0) one user, with the guards.

    Returns an error message string, or None on success. The caller
    flashes the message; a None return means the change and its
    audit event were both recorded.
    """
    db = get_app_db()
    target = db.execute(
        "SELECT id, name, role, is_active FROM users WHERE id = ?",
        (target_id,)).fetchone()
    if target is None:
        return "That account does not exist."
    if not active and target["role"] == ROLE_ADMIN and target["is_active"]:
        # Protect the last active administrator: without one, no
        # staff accounts or scheduling could ever be managed again.
        # (Checked before the self-deactivation guard, so a sole
        # administrator gets this explanation first.)
        active_admins = db.execute(
            "SELECT COUNT(*) AS n FROM users WHERE role = 'administrator'"
            " AND is_active = 1").fetchone()["n"]
        if active_admins <= 1:
            return ("That is the last active administrator account. "
                    "Create another administrator first.")
    if not active and target["id"] == user["id"]:
        # An admin who deactivates themselves would be locked out
        # with no way back except the command line.
        return "You cannot deactivate your own account."
    if bool(target["is_active"]) == bool(active):
        return ("That account is already active."
                if active else "That account is already deactivated.")
    now = _now()
    db.execute("UPDATE users SET is_active = ? WHERE id = ?",
               (1 if active else 0, target_id))
    try:
        record_audit(user["id"], "user", target_id,
                     "USER_ACTIVATED" if active else "USER_DEACTIVATED", now)
        db.commit()
    except Exception:
        db.rollback()
        return "The change could not be recorded. Please try again."
    return None


@bp.route("/admin/users/<int:target_id>/deactivate", methods=["POST"])
@login_required
@role_required(ROLE_ADMIN)
def deactivate_user(target_id):
    error = _set_user_active(current_user(), target_id, active=False)
    flash(error if error else "Account deactivated.")
    return redirect(url_for("main.admin_users"))


@bp.route("/admin/users/<int:target_id>/activate", methods=["POST"])
@login_required
@role_required(ROLE_ADMIN)
def activate_user(target_id):
    error = _set_user_active(current_user(), target_id, active=True)
    flash(error if error else "Account activated.")
    return redirect(url_for("main.admin_users"))


@bp.route("/admin/appointments/<int:appointment_id>/cancel",
          methods=["POST"])
@login_required
@role_required(ROLE_ADMIN)
def admin_cancel_appointment(appointment_id):
    user = current_user()
    now = _now()
    db = get_app_db()
    # One atomic UPDATE: only a Confirmed booking can be cancelled
    # this way. The cancelled record stays in the patient's history,
    # and because the status is no longer Confirmed, the unique
    # index stops blocking the slot — it becomes bookable again
    # (for a future time) without any extra step.
    cur = db.execute(
        "UPDATE appointments SET status = ?, updated_at = ?"
        " WHERE id = ? AND status = ? AND archived_at IS NULL",
        (STATUS_CANCELLED, now, appointment_id, STATUS_CONFIRMED))
    if cur.rowcount != 1:
        db.rollback()
        flash("That appointment cannot be cancelled.")
        return _return_to_admin_queue("confirmed")
    try:
        record_audit(user["id"], "appointment", appointment_id,
                     "APPOINTMENT_CANCELLED", now)
        db.commit()
    except Exception:
        db.rollback()
        flash("The cancellation could not be recorded. Please try again.")
    else:
        flash("Appointment cancelled. The time slot is free again.")
    return _return_to_admin_queue("confirmed")


@bp.route("/admin/appointments/<int:appointment_id>/archive",
          methods=["POST"])
@login_required
@role_required(ROLE_ADMIN)
def archive_appointment(appointment_id):
    user = current_user()
    now = _now()
    db = get_app_db()
    # Soft deletion: only a closed appointment (Completed or
    # Cancelled) can be archived, and the row is kept — archiving
    # sets archived_at, it never deletes. Archived rows leave every
    # active worklist (all list queries filter archived_at IS NULL),
    # but the record and its access rules stay: the assigned
    # clinician can still open its detail page.
    cur = db.execute(
        "UPDATE appointments SET archived_at = ?, updated_at = ?"
        " WHERE id = ? AND status IN ('Completed', 'Cancelled')"
        " AND archived_at IS NULL",
        (now, now, appointment_id))
    if cur.rowcount != 1:
        db.rollback()
        flash("Only Completed or Cancelled appointments can be archived.")
        return _return_to_admin_queue("closed")
    try:
        record_audit(user["id"], "appointment", appointment_id,
                     "APPOINTMENT_ARCHIVED", now)
        db.commit()
    except Exception:
        db.rollback()
        flash("The archiving could not be recorded. Please try again.")
    else:
        flash("Appointment archived.")
    return _return_to_admin_queue("closed")


@bp.route("/admin/audit")
@login_required
@role_required(ROLE_ADMIN)
def audit_history():
    # Metadata only: the audit table stores actor, record, action
    # and time — never passwords, reasons or notes — so there is
    # nothing private to leak on this page. Audit events live in
    # the separate audit database, so actor names are looked up
    # from the app database here (SQLite cannot join across files).
    from .db import get_audit_db
    events = get_audit_db().execute(
        "SELECT id, action, record_type, record_id, actor_id,"
        " created_at FROM audit_events"
        " ORDER BY created_at DESC, id DESC LIMIT 100").fetchall()
    db = get_app_db()
    actor_names = {}
    for row in db.execute("SELECT id, name FROM users").fetchall():
        actor_names[row["id"]] = row["name"]
    return render_template("audit_history.html", user=current_user(),
                           events=events, actor_names=actor_names)


@bp.route("/appointments/archive")
@login_required
def appointment_archive():
    user = current_user()
    sql = (
        "SELECT a.id, a.status, a.appointment_type, a.scheduled_at, a.archived_at,"
        " u.name AS patient_name, c.name AS clinician_name FROM appointments a"
        " JOIN users u ON u.id = a.patient_id"
        " LEFT JOIN users c ON c.id = a.clinician_id WHERE a.archived_at IS NOT NULL"
    )
    scope = {
        ROLE_ADMIN: ("", ()),
        ROLE_PATIENT: (" AND a.patient_id = ?", (user["id"],)),
        ROLE_CLINICIAN: (" AND a.clinician_id = ? AND a.status = 'Completed'", (user["id"],)),
    }
    restriction, params = scope[user["role"]]
    before = request.args.get("before", type=int)
    if before is not None:
        restriction += " AND a.id < ?"
        params += (before,)
    rows = get_app_db().execute(sql + restriction + " ORDER BY a.id DESC LIMIT 26", params).fetchall()
    return render_template("archive.html", rows=rows[:25], show_next=len(rows) > 25,
                           role=user["role"])
