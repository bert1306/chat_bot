import os
from typing import Any, Dict, List, Tuple

import httpx
from bs4 import BeautifulSoup
from docx import Document
from pypdf import PdfReader
from readability import Document as ReadabilityDocument


def _read_txt(path: str) -> str:
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def _read_html(path: str) -> str:
    raw = _read_txt(path)
    soup = BeautifulSoup(raw, "html.parser")
    return soup.get_text("\n")


def _read_docx(path: str) -> str:
    doc = Document(path)
    return "\n".join(p.text for p in doc.paragraphs)


def _read_pdf_pages(path: str) -> List[Tuple[int, str]]:
    reader = PdfReader(path)
    pages: List[Tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        text = page.extract_text() or ""
        pages.append((idx, text))
    return pages


def extract_text_from_file(path: str) -> Tuple[str, Dict[str, Any]]:
    ext = os.path.splitext(path)[1].lower()
    meta: Dict[str, Any] = {"path": path, "ext": ext}

    if ext == ".pdf":
        pages = _read_pdf_pages(path)
        meta["pages"] = [p[0] for p in pages]
        text = "\n".join(p[1] for p in pages)
        return text, meta
    if ext in {".docx"}:
        return _read_docx(path), meta
    if ext in {".html", ".htm"}:
        return _read_html(path), meta
    if ext in {".txt", ".md"}:
        return _read_txt(path), meta

    raise ValueError(f"Unsupported file type: {ext}")


async def fetch_and_extract_url(url: str) -> Tuple[str, Dict[str, Any]]:
    async with httpx.AsyncClient(timeout=30.0, follow_redirects=True) as client:
        resp = await client.get(url)
        resp.raise_for_status()
        html = resp.text

    doc = ReadabilityDocument(html)
    title = doc.short_title()
    content_html = doc.summary(html_partial=True)

    soup = BeautifulSoup(content_html, "html.parser")
    text = soup.get_text("\n")
    meta = {"url": url, "title": title}
    return text, meta


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 120) -> List[str]:
    if not text:
        return []

    chunks: List[str] = []
    start = 0
    length = len(text)

    while start < length:
        end = min(start + chunk_size, length)
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(chunk)
        if end == length:
            break
        start = max(0, end - overlap)

    return chunks


def is_supported_source(path: str) -> bool:
    ext = os.path.splitext(path)[1].lower()
    return ext in {".pdf", ".docx", ".txt", ".md", ".html", ".htm"}


def build_citation_label(source_name: str, chunk_idx: int) -> str:
    return f"{source_name}#C{chunk_idx}"
