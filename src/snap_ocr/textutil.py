"""Text cleanup helpers for raw OCR output."""
from __future__ import annotations

import re


def clean_ocr_text(raw: str) -> str:
    """Tidy raw Tesseract output without changing the words themselves.

    - normalizes line endings
    - strips trailing spaces on each line
    - collapses 3+ blank lines into one blank line
    - removes form-feed page markers Tesseract appends
    - trims leading/trailing blank lines
    """
    if not raw:
        return ""
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\f", "\n")
    lines = [line.rstrip() for line in text.split("\n")]
    cleaned: list[str] = []
    blank_run = 0
    for line in lines:
        if line.strip() == "":
            blank_run += 1
            if blank_run <= 1 and cleaned:
                cleaned.append("")
        else:
            blank_run = 0
            cleaned.append(line)
    while cleaned and cleaned[-1] == "":
        cleaned.pop()
    return "\n".join(cleaned)


def word_count(text: str) -> int:
    return len([w for w in re.split(r"\s+", text.strip()) if w])


def looks_empty(text: str) -> bool:
    """True when OCR found nothing usable (only punctuation/space)."""
    return not re.search(r"[0-9A-Za-z\u0980-\u09FF]", text or "")
