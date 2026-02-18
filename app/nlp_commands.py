import re
from typing import Optional, Tuple

SEARCH_RE = re.compile(r"^(поиск|найди|ищи)\s+(.+)$", re.IGNORECASE)
ASK_RE = re.compile(r"^(спроси|вопрос|ответь)\s+(.+)$", re.IGNORECASE)
SUMMARY_RE = re.compile(r"^(конспект|summary|резюме)(\s+\d+)?$", re.IGNORECASE)
REVIEW_RE = re.compile(r"^(обзор|review)\s+(.+)$", re.IGNORECASE)
SOURCES_RE = re.compile(r"^(источники|sources)$", re.IGNORECASE)
SOURCE_URL_RE = re.compile(r"^(источник|ссылка|добавь\s+ссылку|добавь\s+источник)\s+(https?://\S+)$", re.IGNORECASE)


def parse_natural_command(text: str) -> Optional[Tuple[str, str]]:
    if not text:
        return None
    t = text.strip()

    m = SEARCH_RE.match(t)
    if m:
        return "search", m.group(2).strip()

    m = ASK_RE.match(t)
    if m:
        return "ask", m.group(2).strip()

    m = SUMMARY_RE.match(t)
    if m:
        arg = (m.group(2) or "").strip()
        return "summary", arg

    m = REVIEW_RE.match(t)
    if m:
        return "review", m.group(2).strip()

    m = SOURCES_RE.match(t)
    if m:
        return "sources", ""

    m = SOURCE_URL_RE.match(t)
    if m:
        return "source_url", m.group(2).strip()

    return None
