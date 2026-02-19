import re
from datetime import datetime, timedelta, timezone
from typing import Optional, Tuple

REMINDER_RE = re.compile(
    r"^напомни(?:\s+мне)?\s+через\s+(\d+)\s*(секунд[уы]?|минут[уы]?|час(а|ов)?)\s+(.*)$",
    re.IGNORECASE,
)


def parse_relative_reminder(text: str) -> Optional[Tuple[datetime, str]]:
    if not text:
        return None
    m = REMINDER_RE.match(text.strip())
    if not m:
        return None
    value = int(m.group(1))
    unit = m.group(2).lower()
    message = m.group(4).strip()
    if not message:
        return None

    delta = None
    if unit.startswith("сек"):
        delta = timedelta(seconds=value)
    elif unit.startswith("мин"):
        delta = timedelta(minutes=value)
    elif unit.startswith("час"):
        delta = timedelta(hours=value)

    if delta is None:
        return None
    due_at = datetime.now(timezone.utc) + delta
    return due_at, message
