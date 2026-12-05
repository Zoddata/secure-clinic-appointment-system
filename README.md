# Secure Clinic Appointment Management System — COM7033 Assessment 1


## Redesigned booking and dashboards

Patients can browse the clinician directory, choose an optional preferred clinician
and suggest a date and time. A request becomes a booking when an administrator
confirms a slot. Staff can search the dashboard by patient name, filter by clinician
and London date, and work through up to 12 records per section at a time. Select
**Confirmed today** for the day's schedule. Archived records are available via the
role-specific archive links.

### Update an existing Windows copy

Stop Flask and back up both databases before the first launch of this version.
Extract this ZIP and copy the contents of its `clinic` folder into the existing
project folder. Keep your current `.env`, `instance` and `venv`. Keep the same
encryption key so the app can still read previous appointment reasons and notes.

```powershell
cd C:\Users\GMS\clinic
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe scripts\init_db.py
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe run.py
```

Database initialisation adds the optional `preferred_clinician_id` column if
needed. Existing records use an empty preference. Run the setup and demo against
fictional data.

### Enable the illustrated demo profiles

Sign in as an administrator, open **Manage users**, and create the following
clinician accounts. Use demo passwords of your choice.

| Name | Email | Role |
| --- | --- | --- |
| Dr Maya Shah | `maya.shah@clinic.example` | Clinician |
| Dr Daniel Reed | `daniel.reed@clinic.example` | Clinician |

These names, biographies and AI-generated portraits are fictional. The public
home page can show examples before the accounts are created. Active demo accounts
appear as selectable clinician preferences and in the administrator's timetable.
Other active clinicians appear with their configured name and a generic profile.
Keep the dated AI-use evidence with your assessment materials.

### Scheduling capacity

The demo has 16 half-hour slots per clinician per day. Seven fully booked clinicians
could cover 100 appointments on paper, before breaks and other duties. The
automated tests exercise pagination and search on a 100-request queue. Actual
staff throughput and concurrent production traffic require separate testing.


Patients request appointments, administrators assign clinicians and
schedule consultations, and clinicians manage assigned appointments,
with an audit history and private clinical notes. All users and data
are fictional. Adapted, with tutor approval, from the supplied
Student Support Case Management scenario.

**Status: Stage 6 complete.** Administrators can create staff
accounts and activate or deactivate users (with the last active
administrator protected), cancel confirmed bookings (freeing the
slot), archive Completed or Cancelled appointments (soft deletion),
and review the audit history. The dashboard redesign and
rescheduling arrive after Stage 6 is verified — see
`docs/milestone-plan.md`.

**Database upgrade required: none.** Stage 6 uses the existing
`users`, `appointments` and `audit_events` tables exactly as
created in Stage 1. Your existing accounts, databases, encryption
key and timetable are preserved — just copy the new code over them.

**Database upgrade: one small migration, already repeatable.**
Stage 4 adds a nullable `preferred_at` column to `appointments`.
Fresh databases get it from the schema in `db.py`; an existing
Stage 3 database gets it from the migration in `init_databases()`,
which runs automatically when the app starts and also when you run
`python scripts/init_db.py`. It uses `ALTER TABLE ... ADD COLUMN`,
so existing accounts, requests, encrypted reasons and both
databases are preserved — nothing is deleted or rewritten. Running
it twice changes nothing the second time. Back up `instance/*.db`
first, as a habit, before any migration.

The earlier Student Support app is preserved unchanged at
`../app/` — this clinic project is a separate folder, `clinic/`.

## Project structure

```
clinic/
  run.py                  # start the app: python run.py
  requirements.txt        # pinned dependencies (see below)
  .env.example            # copy to .env and fill in (never commit .env)
  clinic_app/
    __init__.py           # application factory (create_app)
    config.py             # settings from environment variables
    constants.py          # roles, appointment types, statuses, transitions
    db.py                 # two SQLite files + table creation
    crypto.py             # Fernet encryption helpers (wired in Stage 6)
    auth.py               # current user, role checks, login rate limiting
    cli.py                # create-admin / create-clinician commands
    routes.py             # home, health, register, login, logout, dashboards,
                          # appointment request and cancellation, admin confirm,
                          # clinician detail, notes and completion
    slots.py              # booking timetable: 30-min slots 9:00–16:30 London
    timefmt.py            # UTC stored times shown in Europe/London;
                          # London input times parsed to UTC (incl. DST edges)
    templates/            # base, index, register, login, 3 dashboards,
                          # request form, clinician appointment detail,
                          # admin users, audit history, error
    static/css/style.css  # gradient variables, focus, reduced motion,
                          # appointment cards and status badges
  docs/
    requirements-spec.md  # requirements, data model, security controls
    permissions-matrix.md # who may do what (authoritative)
    data-flow.md          # diagram + trust boundaries
    milestone-plan.md     # the 8 stages
  tests/
    test_stage1.py        # pytest, isolated temporary databases
    test_stage2.py        # registration, login, roles, CSRF, rate limiting
    test_stage3.py        # appointment requests, cancellation, encryption, audit
  scripts/
    init_db.py            # create both databases from the command line
```

## Dependencies — what each package is for

| Package | Purpose |
|---|---|
| Flask 3.1.3 | Web framework (routes, templates, sessions) |
| Werkzeug 3.1.3 | Password hashing (`generate_password_hash`) — comes with Flask |
| Flask-WTF 1.2.2 | CSRF protection for forms |
| Flask-Limiter 3.12 | Login rate limiting (5 failed attempts per email + IP, 5 minutes) |
| cryptography 44.0.3 | Fernet authenticated encryption for reasons/notes (used from Stage 3) |
| python-dotenv 1.0.1 | Loads `.env` into the environment at startup (Flask does not do this itself) |
| tzdata 2026.6 | Timezone data for `zoneinfo` — Windows has no system tz database, so without this package London times (including daylight saving) cannot be resolved |
| pytest 8.3.5 | Tests |

## Setup (exact commands, run from `clinic/`)

```bash
cd clinic
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp .env.example .env
# Edit .env: set SECRET_KEY. Generate an encryption key for later stages:
#   venv/bin/python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
#   and paste it as CLINIC_ENCRYPTION_KEY.
venv/bin/python scripts/init_db.py
```

## Setup on Windows (JupyterLab Terminal)

Same steps, with Windows paths. Run these in the JupyterLab Terminal,
from inside the unzipped `clinic/` folder:

```bat
cd clinic
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
REM Edit .env in JupyterLab: set SECRET_KEY. Generate an encryption key:
REM   python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
REM and paste it as CLINIC_ENCRYPTION_KEY.
python scripts\init_db.py
python run.py
```

If you prefer not to activate the venv, use `venv\Scripts\python`
in place of `python` for every command (for example
`venv\Scripts\python -m pytest -q`). Open
http://127.0.0.1:5000 in your browser. Stop the app with `Ctrl + C`.
If port 5000 is already in use, stop the other app first, then run
`python run.py` again.

## Run the app

```bash
venv/bin/python run.py
```

On Windows: `venv\Scripts\python run.py` (or `python run.py` if the
venv is activated).

Open http://127.0.0.1:5000 — you should see the Stage 1 home page.
Stop with `Ctrl + C`.

## Run the tests

```bash
venv/bin/python -m pytest -q
```

On Windows: `venv\Scripts\python -m pytest -q` (or with the venv
activated, `python -m pytest -q`).

Tests use temporary databases, so they never touch `instance/*.db`.
Stage 6 result: 132 tests pass (7 Stage 1 + 23 Stage 2 + 23 Stage 3
+ 37 Stage 4 + 22 Stage 5 + 20 Stage 6).

## Configuration

- `.env` loading: Flask does **not** read `.env` by itself — that is
  why Stage 1 printed the "There are .env files present" message.
  Stage 2 adds `python-dotenv`, loaded in `clinic_app/__init__.py`
  before the config is read. Values from `.env` (or real environment
  variables) override the defaults in `config.py`.
- `SECRET_KEY` — Flask session signing key. **Required:** the app
  refuses to start without a real value (except in automated tests).
  It also refuses the placeholder from `.env.example`. To verify it
  reaches Flask without printing it, run the app — it starts — or
  run the tests, which assert the configured value equals the
  environment value. Never print the key itself.
- `CLINIC_ENCRYPTION_KEY` — Fernet key for reasons/notes, separate
  from `SECRET_KEY`. **Required from Stage 3:** without a valid key
  the app starts, but appointment requests are refused with a clear
  error and nothing is stored unencrypted. Generate one in
  PowerShell and paste it into `.env`:
  ```powershell
  .\venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
  ```
  Then set `CLINIC_ENCRYPTION_KEY=<the output>` in `.env`. Losing
  the key makes encrypted reasons permanently unreadable — there is
  no recovery. Back it up separately from the databases, and never
  put it (or any reason text) in a log.
- `SESSION_COOKIE_SECURE=1` behind HTTPS; `0` for local development.
  Cookies are always `HttpOnly` and `SameSite=Lax`.
- Sessions expire after 30 minutes (set when signing in).
- Login rate limiting: 5 failed sign-in attempts per email address +
  IP address in 5 minutes, then a 429 "Too many attempts" page.
  The store is in memory, so it resets when the app restarts.
- Times are stored in UTC and displayed in Europe/London.

## Demo accounts (fictional — create them yourself)

Public registration creates Patient accounts only. Create the staff
accounts with the local commands below, choosing your own passwords
when prompted (typing is hidden). The passwords in this table are
the ones used for the demo run — use them, or choose your own.

| Role | Email | Password | How to create |
|---|---|---|---|
| Administrator | admin@clinic.example | Admin123! | `flask --app run create-admin` |
| Clinician | clinician@clinic.example | Clinician123! | `flask --app run create-clinician` |
| Patient | pat@clinic.example | Patient123! | Register on the website |

## Stage 2 commands on Windows (PowerShell, from `C:\Users\GMS\clinic`)

```powershell
cd C:\Users\GMS\clinic
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe -m flask --app run create-admin
.\venv\Scripts\python.exe -m flask --app run create-clinician
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe run.py
```

## Stage 3 setup on Windows (PowerShell, from `C:\Users\GMS\clinic`)

No database migration is needed. The one new step is the encryption
key — generate it and put it in `.env` before requesting an
appointment:

```powershell
cd C:\Users\GMS\clinic
.\venv\Scripts\python.exe -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Copy the output and set this line in `.env` (replace the placeholder):

```text
CLINIC_ENCRYPTION_KEY=<paste the generated key here>
```

Then run the tests and start the app:

```powershell
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe run.py
```

If the key is missing or invalid, the app still starts, but
submitting a request shows "Appointments cannot be recorded right
now because encryption is not configured" and stores nothing. Fix
it by setting a valid `CLINIC_ENCRYPTION_KEY` in `.env` and
restarting the app.

## Stage 3 browser checklist (Chrome)

1. Sign in as the patient (pat@clinic.example / Patient123!) —
   the dashboard shows "You have no appointments yet" the first time.
2. Click "Request an appointment", choose a type and write a short
   reason (10–500 characters) — you return to the dashboard with
   "Your appointment request has been submitted", and the new card
   shows the type, a "Requested" badge and the submission date.
3. Refresh the dashboard — no second request is created.
4. Submit with an empty reason — "Reason must be 10–500 characters."
   Submit with an invalid type (edit the form in DevTools if you
   want to test this) — "Choose a valid appointment type."
5. Click "Cancel this appointment" on a Requested card — it becomes
   "Cancelled" and stays visible in your history. Clicking cancel
   again says "That appointment cannot be cancelled."
6. Sign in as a second patient — the first patient's appointments
   are not listed.
7. Sign in as the clinician or administrator and open
   /appointments/new — 403 Access denied.

## Stage 4 setup on Windows (PowerShell, from `C:\Users\GMS\clinic`)

Back up your databases first (a habit before any migration), then
install the new dependency, apply the migration, run the tests and
start the app:

```powershell
cd C:\Users\GMS\clinic
Copy-Item instance\clinic.db instance\clinic.db.bak
Copy-Item instance\audit.db instance\audit.db.bak
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe scripts\init_db.py
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe run.py
```

The migration adds the `preferred_at` column to your existing
`clinic.db` and keeps every account, request and encrypted reason.
It is repeatable — running `scripts\init_db.py` again changes
nothing. It also runs automatically when the app starts, so the
explicit command is a belt-and-braces check you can run first and
see succeed. If you have not created the fictional staff accounts
yet, create them with the existing CLI commands (they prompt for a
hidden password; use the demo passwords from the Demo accounts
section):

```powershell
.\venv\Scripts\python.exe -m flask --app run create-admin
.\venv\Scripts\python.exe -m flask --app run create-clinician
```

**Double-booking note:** the app has no appointment duration yet,
so the duplicate check covers matching start times only — one
Confirmed booking per clinician per start time, enforced by a
database unique index, so two administrators confirming the same
slot at the same moment cannot both succeed. The timetable also
checks availability just before confirming, so a slot booked since
the admin opened the page is rejected with "already has an
appointment at that time" instead of being silently overwritten.
Adding a duration would extend the check to overlapping intervals;
that is a documented Stage 6 decision, not a Stage 4 change.

**Booking timetable:** on each Requested card the admin chooses a
clinician and a date, then "Show available times" displays
30-minute slots from 9:00 am to 5:00 pm London time (last start
4:30 pm). Confirmed slots show "Booked" and are disabled, past
slots show "Past" and are disabled, and the patient's preferred
time is marked "Preferred" when it lands on a free slot. A slot
booked for one clinician stays available for another. If the
preference falls outside clinic hours or is already booked, the
admin simply picks another slot — the preferred time stays visible
as a suggestion. Hours, 30-minute boundaries and availability are
all re-checked on the server when confirming, so editing the form
in the browser cannot book 14:15, 8:30 am or an already-taken slot.

## Stage 4 browser checklist (Chrome) — request to confirmation

1. Sign in as the patient (pat@clinic.example / Patient123!),
   click "Request an appointment", choose a type, write a reason
   and pick a "Preferred date and time" — the dashboard card shows
   "Preferred time" and "Not scheduled yet."
2. Try a past preferred time — "Choose a future date and time."
   (Daylight-saving edges are covered by tests: a time that never
   happens, or happens twice, is rejected with a clear message.)
3. Sign in as the administrator (admin@clinic.example / Admin123!)
   — the dashboard queue shows the patient name, type, submission
   date and the preferred time. The private reason is not shown.
4. In that card, choose the clinician and a date, then click "Show
   available times" — a grid of 30-minute slots appears from 9:00 am
   to 4:30 pm. Your patient's preferred time is marked "Preferred"
   when it is free. Click a free slot to confirm — the card moves to
   "Confirmed appointments" and the message names the clinician.
5. Confirm the same clinician at the same time for a second request
   — the slot now shows "Booked" and is disabled, and confirming it
   anyway says "That clinician already has an appointment at that
   time." The same time is still free for a different clinician.
6. Sign in as the clinician (clinician@clinic.example /
   Clinician123!) — the dashboard lists the confirmed appointment
   with the patient name and scheduled time.
7. Sign in as the patient again — the card now shows "Confirmed
   time" instead of the preferred time, and the Cancel button is
   gone (only Requested appointments can be cancelled).

## Stage 5 setup on Windows (PowerShell, from `C:\Users\GMS\clinic`)

No new dependency and no migration for Stage 5. The same commands
as Stage 4:

```powershell
cd C:\Users\GMS\clinic
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe scripts\init_db.py
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe run.py
```

## Stage 5 browser checklist (Chrome) — using your confirmed booking

1. Sign in as the clinician (clinician@clinic.example /
   Clinician123!) — the dashboard lists the confirmed appointment.
2. Click "Open appointment" — the detail page shows the patient
   name, type, confirmed time, "Confirmed" badge and the patient's
   reason in plain text.
3. Type a short private note and click "Save note" — the note
   appears on the page with the time it was saved, and the
   appointment is still Confirmed.
4. Click "Mark as Completed" — you return to the dashboard, the
   appointment has moved to "Completed consultations", and opening
   it again still shows the note (the note and complete forms are
   gone).
5. Sign in as the patient — the card shows a "Completed" badge.
   The note and the reason are not on the patient dashboard.
6. Sign in as the administrator — the admin pages show no note and
   no reason, and opening the clinician detail URL directly gives
   "Access denied".

## How note and completion failures are handled

Adding a note writes the encrypted note first (uncommitted), then
its `NOTE_CREATED` audit event. Completing writes the status
change first, then `APPOINTMENT_COMPLETED`. If the audit write
fails, the change is rolled back and the user is told it "could
not be recorded" — never shown a success message for an action
that did not happen. If encryption is not configured (missing or
invalid `CLINIC_ENCRYPTION_KEY`), notes are refused with a clear
error and nothing is saved; the detail page says the reason cannot
be shown instead of displaying anything unreadable. The documented
limitation stands: the two SQLite files cannot commit atomically,
so a disk failure at the final commit could leave an audit row for
an unrecorded change.

## Stage 6 setup on Windows (PowerShell, from `C:\Users\GMS\clinic`)

No new dependency and no migration for Stage 6:

```powershell
cd C:\Users\GMS\clinic
.\venv\Scripts\python.exe -m pip install -r requirements.txt
.\venv\Scripts\python.exe scripts\init_db.py
.\venv\Scripts\python.exe -m pytest -q
.\venv\Scripts\python.exe run.py
```

## Stage 6 browser checklist (Chrome)

1. Sign in as the administrator — the dashboard now has "Manage
   users" and "Audit history" buttons.
2. Open "Manage users" — create a staff clinician account (name,
   email, password, role Clinician). Sign out and sign in as the
   new clinician to confirm it works, then sign back in as admin.
3. On "Manage users", deactivate that clinician — signing in as
   them now fails with "Invalid email or password." Activate them
   again to restore access. Try deactivating your own admin
   account: with only one administrator it says "last active
   administrator" and refuses.
4. On the dashboard, cancel a confirmed appointment — it leaves
   the Confirmed list, the patient sees it as Cancelled, and the
   timetable slot becomes free again (open the timetable for that
   clinician and date: the slot is no longer Booked).
5. In "Closed appointments", archive a Completed or Cancelled
   appointment — it disappears from the worklists. The record is
   still in the database, and the assigned clinician can still open
   its detail page, where it says it is archived.
6. Open "Audit history" — each event shows who did it, what
   changed and when (newest first). No appointment reason or
   clinical note appears there.

**Known behaviour, not a bug:** deactivating a user blocks their
sign-in immediately (including an existing session, on their next
request), but it does not cancel their existing bookings — cancel
those first from the dashboard if needed. There is no role-change
(demotion) screen in Stage 6, so no demotion guard was needed;
the last-admin guard covers deactivation.

When `create-admin` / `create-clinician` prompt for a password,
typing is hidden — type the password, press Enter, type it again
to confirm. Open http://127.0.0.1:5000 afterwards.

## Stage 2 browser checklist

1. Open http://127.0.0.1:5000 — home page loads, with Sign in /
   Register links.
2. Register as a patient (pat@clinic.example / Patient123!) — you
   land on the sign-in page with "Account created."
3. Register the same email again — "That email is already registered."
4. Register with mismatched passwords — "Passwords do not match."
5. Sign in as the patient — Patient dashboard shows your name and
   the role `patient`.
6. While signed in as the patient, open
   http://127.0.0.1:5000/dashboard/clinician — 403 Access denied.
7. Sign out (button, top right) — back at the sign-in page; opening
   /dashboard now sends you to sign-in.
8. Sign in with the wrong password — "Invalid email or password."
   (Same message for an unknown email.)
9. Sign in as the clinician — Clinician dashboard. As the admin —
   Administrator dashboard. Each wrong-role dashboard gives 403.
10. Sign in 6 times with a wrong password for one email — the 6th
    attempt shows "Too many attempts" (429). Wait 5 minutes, or
    restart the app, to clear it.

## Two databases — why, and the limits

`instance/clinic.db` holds users, appointments and notes.
`instance/audit.db` holds only audit events (actor, record, action,
time — never passwords, reasons or notes). Separation makes audit
data easier to back up and review independently, and one faulty file
does not destroy the other. It is **not** tamper-proof: both files are
on the same server, written by the same process, and SQLite cannot
enforce foreign keys across files. See `docs/requirements-spec.md` §7
for the failed-audit-write rule.

**Audit failure, in practice (Stage 3):** creating or cancelling an
appointment writes the business change first (uncommitted), then its
audit event. If the audit write fails, the business change is rolled
back and the user is told it "could not be recorded" — they are
never shown a success message for an action that was not recorded.
One residual limit: the two files cannot commit atomically, so if
the final commit itself failed after the audit row was written, an
audit row could exist for an unrecorded change. That case is
essentially a disk failure, and it is recorded as a limitation in
the evaluation.

## AI-use statement (placeholder for your own statement)

Fill this in before submission, following your university's wording:
what AI contributed, and what you implemented, checked and understood
yourself. Keep dated evidence (for example, this chat) in an appendix.
