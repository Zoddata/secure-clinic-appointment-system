"""Clinic booking timetable: 30-minute slots, 9:00 am–5:00 pm London.

Rules (enforced here for display, and again on the server when an
admin confirms — see routes.confirm_appointment):
- Slots start every 30 minutes: 9:00, 9:30, ..., 16:30. 4:30 pm is
  the last start; the clinic closes at 5:00 pm.
- A slot is Booked when the clinician already has a Confirmed
  appointment starting at that time. The same time can still be
  free for a different clinician.
- A slot is Past when its start time is not in the future.
- The patient's preferred time is only a suggestion: it is marked
  "Preferred" when it lands on a free slot, and otherwise the admin
  simply picks another slot.

The app has no appointment duration yet, so a slot is one start
time, not an interval — the double-booking check covers matching
start times only (see the unique index in db.py).
"""
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .constants import DISPLAY_TIMEZONE

_LONDON = ZoneInfo(DISPLAY_TIMEZONE)

FIRST_SLOT_MINUTES = 9 * 60      # 9:00 am
LAST_SLOT_MINUTES = 16 * 60 + 30  # 4:30 pm is the last start
SLOT_STEP_MINUTES = 30


def slot_starts():
    """All slot start times as minutes after midnight, 9:00–16:30."""
    return list(range(FIRST_SLOT_MINUTES, LAST_SLOT_MINUTES + 1,
                      SLOT_STEP_MINUTES))


def slot_label(minutes):
    """Minutes after midnight -> "09:00" (24-hour, matches the picker)."""
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def slot_error_for_utc(scheduled_utc):
    """Check a stored UTC time against clinic hours and boundaries.

    Returns a user-facing error message, or None when the time is a
    valid slot start. The caller must already have checked that the
    time is in the future and parses as London time.
    """
    local = datetime.strptime(
        scheduled_utc, "%Y-%m-%d %H:%M:%S").replace(
        tzinfo=timezone.utc).astimezone(_LONDON)
    start = local.hour * 60 + local.minute
    if local.minute not in (0, SLOT_STEP_MINUTES):
        return ("Choose a 30-minute slot starting on the hour or half "
                "hour.")
    if start < FIRST_SLOT_MINUTES or start > LAST_SLOT_MINUTES:
        return "Choose a slot between 9:00 am and 4:30 pm."
    return None


def parse_slot_date(date_text):
    """Validate a "YYYY-MM-DD" date from the admin's date picker.

    Returns a date, or raises ValueError with a user-facing message.
    """
    try:
        day = date.fromisoformat((date_text or "").strip())
    except ValueError:
        raise ValueError("Choose a valid date.") from None
    if day < datetime.now(_LONDON).date():
        raise ValueError("Choose today or a future date.")
    return day


def day_slots(db, clinician_id, day, preferred_utc=None, now=None):
    """Slots for one clinician on one London date.

    Each slot is a dict: label ("09:00"), value ("09:00", for the
    form), status ("available", "booked" or "past") and is_preferred
    (True when the patient's preferred time is this free slot).
    `now` is injectable so tests can pin "the current time".
    """
    now = now or datetime.now(_LONDON)
    # Confirmed start times for this clinician, as London "HH:MM".
    booked = set()
    for row in db.execute(
            "SELECT scheduled_at FROM appointments"
            " WHERE clinician_id = ? AND status = 'Confirmed'"
            " AND archived_at IS NULL", (clinician_id,)).fetchall():
        local = datetime.strptime(
            row["scheduled_at"], "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc).astimezone(_LONDON)
        if local.date() == day:
            booked.add(local.strftime("%H:%M"))
    preferred_label = ""
    if preferred_utc:
        preferred_local = datetime.strptime(
            preferred_utc, "%Y-%m-%d %H:%M:%S").replace(
            tzinfo=timezone.utc).astimezone(_LONDON)
        # Only a preference on this date can mark a slot.
        if preferred_local.date() == day:
            preferred_label = preferred_local.strftime("%H:%M")
    slots = []
    for start in slot_starts():
        label = slot_label(start)
        slot_time = datetime.combine(day, time(start // 60, start % 60),
                                     tzinfo=_LONDON)
        if label in booked:
            status = "booked"
        elif slot_time <= now:
            status = "past"
        else:
            status = "available"
        slots.append({"label": label, "value": label, "status": status,
                      "is_preferred": bool(preferred_label)
                      and label == preferred_label
                      and status == "available"})
    return slots
