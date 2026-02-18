from typing import List


def parse_command_arg(text: str, command: str) -> str:
    if not text:
        return ""
    return text.replace(f"/{command}", "", 1).strip()


def split_long_text(text: str, limit: int = 3800) -> List[str]:
    if text is None:
        return []
    if len(text) <= limit:
        return [text]
    parts = []
    start = 0
    while start < len(text):
        parts.append(text[start : start + limit])
        start += limit
    return parts
