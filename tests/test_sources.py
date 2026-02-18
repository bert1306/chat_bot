import os
import tempfile

import pytest
from docx import Document
from pypdf import PdfWriter

from app.sources import extract_text_from_file, is_supported_source


def test_is_supported_source():
    assert is_supported_source("a.pdf")
    assert is_supported_source("a.docx")
    assert is_supported_source("a.txt")
    assert is_supported_source("a.html")
    assert not is_supported_source("a.exe")


def test_extract_text_txt_and_html():
    with tempfile.TemporaryDirectory() as tmp:
        txt_path = os.path.join(tmp, "note.txt")
        html_path = os.path.join(tmp, "page.html")

        with open(txt_path, "w", encoding="utf-8") as f:
            f.write("hello txt")
        with open(html_path, "w", encoding="utf-8") as f:
            f.write("<html><body><h1>hello html</h1></body></html>")

        text, meta = extract_text_from_file(txt_path)
        assert "hello txt" in text
        assert meta["ext"] == ".txt"

        text, meta = extract_text_from_file(html_path)
        assert "hello html" in text
        assert meta["ext"] == ".html"


def test_extract_text_docx():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "doc.docx")
        doc = Document()
        doc.add_paragraph("hello docx")
        doc.save(path)

        text, meta = extract_text_from_file(path)
        assert "hello docx" in text
        assert meta["ext"] == ".docx"


def test_extract_text_pdf_blank_page():
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "file.pdf")
        writer = PdfWriter()
        writer.add_blank_page(width=200, height=200)
        with open(path, "wb") as f:
            writer.write(f)

        text, meta = extract_text_from_file(path)
        assert meta["ext"] == ".pdf"
        assert meta.get("pages") == [1]
        assert text == "" or isinstance(text, str)
