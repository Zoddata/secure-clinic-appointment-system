# Requirements specification — Secure Clinic Appointment Management System

COM7033 Assessment 1, Secure Software Development. Due 7 December 2026.
Adapted, with tutor approval, from the supplied Student Support Case
Management scenario to a clinic. All users and data are fictional.

## 1. Business goal

A small clinic needs a website where patients request appointments,
administrators assign clinicians and schedule consultations, and
clinicians manage their assigned appointments. The system must improve
accountability (audit history) and protect private consultation notes
(role-based access).

## 2. Scope

In scope: registration, sign-in/out, appointment requests, admin
assignment and confirmation, clinician notes and completion,
cancellation, archiving (soft deletion), account management, audit
history, the security controls in §6, responsive layout.

Out of scope: real patient data, email/SMS reminders, payments,
video consultations, integration with any real health record system,
production hosting. The Flask development server is for local demo
only; deployment is documented separately (Stage 8).

## 3. Functional requirements

| ID | Requirement |
|---|---|
| FR1 | A visitor can self-register; registration always creates a Patient account. |
| FR2 | A registered user can sign in and out; sessions expire after 30 minutes. |
| FR3 | A patient can submit an appointment request: type + short reason. Status becomes Requested. |
| FR4 | A patient can view only their own appointments, status and scheduled date/time. |
| FR5 | A patient can cancel their own appointment while it is Requested. |
| FR6 | An administrator can assign an active clinician and set a future date/time, confirming the request (Requested → Confirmed). |
| FR7 | The system prevents two Confirmed appointments for the same clinician at the same time. |
| FR8 | A clinician can view only appointments assigned to them. |
| FR9 | A clinician can read and add private notes for their assigned appointments. |
| FR10 | A clinician can mark an assigned Confirmed appointment as Completed. |
| FR11 | An administrator can cancel a Confirmed appointment. |
| FR12 | An administrator can archive a Completed or Cancelled appointment; archived records leave active lists but stay stored. |
| FR13 | An administrator can create staff (clinician/administrator) accounts and manage accounts, including activation and role changes. |
| FR14 | The first administrator is created by a local command, never by public registration. |
| FR15 | An administrator can review an audit history showing who did what and when. |
| FR16 | Clinical notes are private: patients and administrators cannot read them. |
| FR17 | The appointment reason is not shown to administrators unless a specific operational need is documented and approved (none is documented yet, so it is hidden). |

## 4. Data model

| Table | Columns |
|---|---|
| users | id, name, email (unique), password_hash, role, is_active, created_at |
| appointments | id, patient_id, clinician_id (nullable), appointment_type, reason_encrypted, status, created_at, updated_at, scheduled_at (nullable), archived_at (nullable) |
| clinical_notes | id, appointment_id, author_id, note_encrypted, created_at |
| audit_events (separate file, audit.db) | id, actor_id (nullable), record_type, record_id (nullable), action, created_at |

Appointment types: General, Prescription, Mental Health, Referral, Other.
Statuses and allowed transitions:

- Requested → Confirmed, Cancelled
- Confirmed → Completed, Cancelled
- Completed → (none) | Cancelled → (none)

Any transition not listed is rejected by the server, even if a user
edits the form in the browser. Archiving is separate: it sets
`archived_at` and hides the row from active lists. It is soft deletion,
not hard deletion — **confirm with the tutor whether this satisfies
the rubric's delete criterion** before final submission.

Times: every timestamp is stored in UTC as text `YYYY-MM-DD HH:MM:SS`.
`scheduled_at` is stored in UTC and displayed in Europe/London.
Storing one timezone avoids summer/winter ambiguity.

## 5. Permissions

See `docs/permissions-matrix.md` — it is the authoritative matrix.
Summary: patients see only their own appointments and never see notes;
clinicians see only their assigned appointments and their notes;
administrators schedule and manage accounts and audit, but never see
notes or reasons. Every route enforces its checks on the server, not
just by hiding links in the template.

## 6. Security controls (what each protects)

| Control | Protects against |
|---|---|
| Werkzeug password hashing (`generate_password_hash`) | Stolen database revealing passwords. Passwords are never stored in plain text. |
| Server-side role + record checks on every route | Users reaching another patient's appointment or an unassigned clinician reading notes. |
| Flask-WTF CSRF tokens on state-changing forms | A malicious site submitting a form as a signed-in user. |
| Session expiry (30 min), HttpOnly + SameSite=Lax cookies, Secure flag behind HTTPS, session cleared on sign-in/out | Session theft and session fixation. |
| Login rate limiting (Flask-Limiter; Stage 2: 5 failed attempts → 5-minute lock, as in the Student Support app) | Password guessing. In-memory in development; a shared store is needed if the app ever runs on more than one server. |
| Server-side validation (lengths, allowed types/dates, transitions) + parameterised SQL + Jinja autoescaping | Invalid data, SQL injection, cross-site scripting. |
| Fernet authenticated encryption for reasons and notes (`cryptography`) | Anyone reading the database file seeing private health text. Losing the key makes that text permanently unreadable — back the key up separately from the databases. |
| Audit events in a separate SQLite file, metadata only (no passwords, reasons or notes) | Missing accountability; and a fault in the app database does not destroy the audit trail. See §7 for limits. |

## 7. Audit policy and the separate audit database

Purpose of separation: independent backup/retention, and one faulty
database does not take the other down. Limits: both files are on the
same server and written by the same process, so this is not
tamper-proof; SQLite cannot enforce foreign keys across files; a
business change and its audit row cannot commit atomically across two
files.

Failed audit write rule: if the audit write fails, the action is
treated as failed. The user is told the action did not complete and
is asked to try again — never shown a success message for an action
that was not recorded. (Implemented in Stage 6.)

## 8. Assumptions and open questions

1. Soft deletion (archiving) is assumed to meet the rubric's delete
   criterion — to be confirmed with the tutor.
2. No operational need for administrators to read appointment reasons
   has been documented, so reasons are hidden from them.
3. All demo data is fictional; no real patient information is used.
4. Single-server deployment is assumed; rate limiting and sessions
   are in-memory / cookie-based accordingly.
