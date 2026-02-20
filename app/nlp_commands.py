import re
from typing import Optional, Tuple

SEARCH_RE = re.compile(r"^(поиск|найди|ищи)\s+(.+)$", re.IGNORECASE)
ASK_RE = re.compile(r"^(спроси|вопрос|ответь)[:\s-]+\s*(.+)$", re.IGNORECASE)
SUMMARY_RE = re.compile(r"^(конспект|summary|резюме)(\s+\d+)?$", re.IGNORECASE)
REVIEW_RE = re.compile(r"^(обзор|review)\s+(.+)$", re.IGNORECASE)
SOURCES_RE = re.compile(r"^(источники|sources)$", re.IGNORECASE)
SOURCE_URL_RE = re.compile(r"^(источник|ссылка|добавь\s+ссылку|добавь\s+источник)\s+(https?://\S+)$", re.IGNORECASE)
CHAT_RECENT_RE = re.compile(r"^(о\s+чем\s+там\??|что\s+в\s+(этих|этом)\s+документ(ах|е)\??|что\s+в\s+них\??)$", re.IGNORECASE)
WHAT_SAVED_RE = re.compile(r"^(что\s+у\s+тебя\s+уже\s+сохранено\??|что\s+сохранено\??|что\s+уже\s+есть\??)$", re.IGNORECASE)
DUMP_TEXT_RE = re.compile(r"^(выгрузи\s+текст|покажи\s+текст|текст\s+из\s+источников|покажи\s+содержание)\b.*$", re.IGNORECASE)
DUMP_ORIG_RE = re.compile(r"\b(оригинал|цитат[ауы]|как\s+в\s+источнике)\b", re.IGNORECASE)
COUNT_FILES_RE = re.compile(r"^сколько\s+файлов\b.*$|^файлов\s+сколько\b.*$", re.IGNORECASE)
COUNT_FORWARDED_RE = re.compile(r"^сколько\s+пересланных\b.*$|^пересланных\s+сколько\b.*$|^переслано\s+сообщений\b.*$", re.IGNORECASE)
COUNT_SOURCES_RE = re.compile(r"^сколько\s+источников\b.*$|^источников\s+сколько\b.*$", re.IGNORECASE)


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

    m = CHAT_RECENT_RE.match(t)
    if m:
        return "chat_recent", ""

    m = WHAT_SAVED_RE.match(t)
    if m:
        return "what_saved", ""

    m = DUMP_TEXT_RE.match(t)
    if m:
        if DUMP_ORIG_RE.search(t):
            return "dump_original", ""
        return "dump_text", ""

    m = COUNT_FILES_RE.match(t)
    if m:
        return "count_files", ""

    m = COUNT_FORWARDED_RE.match(t)
    if m:
        return "count_forwarded", ""

    m = COUNT_SOURCES_RE.match(t)
    if m:
        return "count_sources", ""

    return None
