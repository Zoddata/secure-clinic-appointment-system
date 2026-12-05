"""Display and input times: stored in UTC, shown/entered in Europe/London.

The database keeps every timestamp in UTC (see db.py). These helpers
convert between the two:
- format_london(): stored UTC text -> "05 Dec 2026, 14:30" for display.
- utc_to_input(): stored UTC text -> "2026-12-05T14:30" for a
  datetime-local form field.
- parse_london_datetime(): a datetime-local value typed by a user,
  read as a Europe/London wall-clock time -> stored UTC text.
  A missing value returns None (the field is optional).

Daylight-saving edge cases: London's clocks go forward in spring
(01:00–02:00 never happens) and back in autumn (01:00–02:00 happens
twice). A time that does not exist, or that happens twice, is
rejected with a clear message instead of being silently guessed.
Times must also be in the future.
"""
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from .constants import DISPLAY_TIMEZONE

_LONDON = ZoneInfo(DISPLAY_TIMEZONE)


def format_london(utc_text):
    if not utc_text:
        return ""
    try:
        moment = datetime.strptime(utc_text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return utc_text
    moment = moment.replace(tzinfo=timezone.utc).astimezone(_LONDON)
    return moment.strftime("%d %b %Y, %H:%M")


def utc_to_input(utc_text):
    """Stored UTC text -> datetime-local value ("2026-12-05T14:30")."""
    if not utc_text:
        return ""
    try:
        moment = datetime.strptime(utc_text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return moment.replace(tzinfo=timezone.utc).astimezone(_LONDON).strftime(
        "%Y-%m-%dT%H:%M")


def utc_to_date(utc_text):
    """Stored UTC text -> date-picker value ("2026-12-05", London date)."""
    if not utc_text:
        return ""
    try:
        moment = datetime.strptime(utc_text, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return ""
    return moment.replace(tzinfo=timezone.utc).astimezone(_LONDON).strftime(
        "%Y-%m-%d")


def parse_london_datetime(value):
    """Parse a datetime-local value as Europe/London local time.

    Returns the instant as UTC text ("YYYY-MM-DD HH:MM:SS"), or None
    for an empty value. Raises ValueError with a user-facing message
    for an invalid, past, nonexistent or ambiguous time.
    """
    value = (value or "").strip()
    if not value:
        return None
    try:
        naive = datetime.strptime(value, "%Y-%m-%dT%H:%M")
    except ValueError:
        raise ValueError("Enter a valid date and time.") from None
    first = naive.replace(tzinfo=_LONDON, fold=0)
    second = naive.replace(tzinfo=_LONDON, fold=1)
    utc_moment = first.astimezone(timezone.utc)
    if utc_moment.astimezone(_LONDON).replace(tzinfo=None) != naive:
        # The clocks go forward: this wall-clock time never happens.
        # (Checked first: a gap time also has differing fold offsets,
        # so it must not be reported as "happens twice".)
        raise ValueError(
            "That time does not exist because the clocks go forward. "
            "Choose a different time.")
    if first.utcoffset() != second.utcoffset():
        # The clocks go back: this wall-clock time happens twice.
        raise ValueError(
            "That time happens twice because the clocks go back. "
            "Choose a different time.")
    if utc_moment <= datetime.now(timezone.utc):
        raise ValueError("Choose a future date and time.")
    return utc_moment.strftime("%Y-%m-%d %H:%M:%S")
