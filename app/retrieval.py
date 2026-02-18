from typing import Any, Dict, List, Tuple


def build_context(chunks: List[Dict[str, Any]]) -> Tuple[str, List[Dict[str, Any]]]:
    lines: List[str] = []
    used: List[Dict[str, Any]] = []

    for idx, ch in enumerate(chunks, start=1):
        label = f"S{idx}"
        source_name = ch.get("source_name") or "source"
        chunk_idx = ch.get("chunk_index")
        header = f"[{label}] {source_name} (chunk {chunk_idx})"
        text = ch.get("text") or ""
        lines.append(header)
        lines.append(text)
        lines.append("")
        used.append({"label": label, "source_name": source_name, "chunk_index": chunk_idx})

    return "\n".join(lines).strip(), used


def format_citations(used: List[Dict[str, Any]]) -> str:
    parts: List[str] = []
    for u in used:
        parts.append(f"{u['label']}={u['source_name']}#C{u['chunk_index']}")
    return "; ".join(parts)
