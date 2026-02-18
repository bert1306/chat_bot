import re
from typing import Optional

HELP_PATTERNS = [
    r"что умеешь",
    r"что ты умеешь",
    r"что можешь",
    r"что еще можешь",
    r"напомни что можешь",
    r"help",
    r"/help",
]

QUESTION_RE = re.compile(r"\?$|\b(что|где|когда|почему|зачем|как)\b", re.IGNORECASE)


def is_help_request(text: str) -> bool:
    if not text:
        return False
    t = text.strip().lower()
    return any(re.search(p, t) for p in HELP_PATTERNS)


def is_question(text: str) -> bool:
    if not text:
        return False
    return bool(QUESTION_RE.search(text.strip()))


def extract_user_query(text: str) -> Optional[str]:
    if not text:
        return None
    return text.strip()
