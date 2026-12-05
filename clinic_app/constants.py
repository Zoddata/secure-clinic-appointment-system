"""Shared constants: roles, appointment types, statuses, transitions.

One place for these values so routes, validation and tests all agree.
A beginner can read this file and know the whole workflow.
"""

# Roles — keep the exact strings used in the users.role column.
ROLE_PATIENT = "patient"
ROLE_CLINICIAN = "clinician"
ROLE_ADMIN = "administrator"
ROLES = (ROLE_PATIENT, ROLE_CLINICIAN, ROLE_ADMIN)

# Appointment types a patient may choose from. Nothing else is accepted.
APPOINTMENT_TYPES = ("General", "Prescription", "Mental Health", "Referral", "Other")

# Appointment statuses.
STATUS_REQUESTED = "Requested"
STATUS_CONFIRMED = "Confirmed"
STATUS_COMPLETED = "Completed"
STATUS_CANCELLED = "Cancelled"
STATUSES = (STATUS_REQUESTED, STATUS_CONFIRMED, STATUS_COMPLETED, STATUS_CANCELLED)

# Allowed status changes: current status -> set of statuses it may move to.
# Anything not listed here is rejected by the server (Stage 4/5 enforce this).
# Archiving is not a status change: it sets archived_at and hides the row
# from active lists (soft deletion). See docs/requirements-spec.md.
ALLOWED_TRANSITIONS = {
    STATUS_REQUESTED: {STATUS_CONFIRMED, STATUS_CANCELLED},
    STATUS_CONFIRMED: {STATUS_COMPLETED, STATUS_CANCELLED},
    STATUS_COMPLETED: set(),
    STATUS_CANCELLED: set(),
}

# Display timezone for scheduled times. Times are STORED in UTC (see db.py)
# and converted to this timezone only when shown to a user.
DISPLAY_TIMEZONE = "Europe/London"
