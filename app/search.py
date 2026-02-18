from datetime import datetime
from typing import Any, Dict, List


def _fmt_time(iso_ts: str) -> str:
    try:
        dt = datetime.fromisoformat(iso_ts.replace("Z", "+00:00"))
        return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        return iso_ts


def format_results(rows: List[Dict[str, Any]]) -> str:
    if not rows:
        return "Ничего не нашел."

    lines: List[str] = []
    for r in rows:
        ts = _fmt_time(r.get("created_at", ""))
        kind = r.get("kind", "")
        text = (r.get("text") or "").strip()
        if len(text) > 160:
            text = text[:157] + "..."
        tags = r.get("tags") or ""
        tag_str = f" | #{tags}" if tags else ""
        lines.append(f"[{ts}] {kind}: {text}{tag_str}")

    return "\n".join(lines)
