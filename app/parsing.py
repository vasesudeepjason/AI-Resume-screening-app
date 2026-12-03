"""Turn an uploaded CV file (PDF, Word, plain text) into clean text."""
from __future__ import annotations

import io
import re

# Zero-width and other invisible characters. They are sometimes used to hide
# text inside a CV, so we count them before stripping them out.
_INVISIBLE = re.compile("[​‌‍⁠﻿­]")


def extract_text(filename: str, data: bytes) -> tuple[str, int]:
    """Return (clean_text, hidden_character_count) for one uploaded file."""
    name = filename.lower()
    if name.endswith(".pdf"):
        from pypdf import PdfReader

        reader = PdfReader(io.BytesIO(data))
        raw = "\n".join((page.extract_text() or "") for page in reader.pages)
    elif name.endswith(".docx"):
        import docx

        doc = docx.Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        raw = "\n".join(parts)
    else:
        raw = _decode(data)
    return clean_text(raw)


def _decode(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeError:
            continue
    return data.decode("utf-8", errors="ignore")


def clean_text(raw: str) -> tuple[str, int]:
    hidden = len(_INVISIBLE.findall(raw))
    text = _INVISIBLE.sub("", raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", " ")
    text = re.sub(r"[  ]{2,}", " ", text)
    text = "\n".join(line.strip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text, hidden
