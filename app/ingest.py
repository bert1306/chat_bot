import re
from typing import List, Tuple

URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
TAG_RE = re.compile(r"#(\w+)")


def extract_info(text: str) -> Tuple[List[str], List[str]]:
    if not text:
        return [], []
    urls = URL_RE.findall(text)
    tags = [t.lower() for t in TAG_RE.findall(text)]
    return urls, tags


def guess_kind(text: str) -> str:
    if not text:
        return "file"
    t = text.strip().lower()
    if t.startswith(("todo", "task", "сделать", "задача")):
        return "task"
    return "note"
