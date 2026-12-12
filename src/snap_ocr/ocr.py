"""Tesseract OCR runner.

The released Windows .exe bundles Tesseract (with ben+eng language data)
inside itself via PyInstaller, so a downloader needs no separate install.
When running from source, a system Tesseract on PATH is used instead.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from .table import tsv_to_table
from .textutil import clean_ocr_text

LANGUAGES = {
    "Bangla + English": "ben+eng",
    "English only": "eng",
    "Bangla only": "ben",
}
DEFAULT_LANGUAGE = "ben+eng"


class TesseractNotFound(RuntimeError):
    pass


class OcrFailed(RuntimeError):
    pass


def _bundled_candidates() -> list[Path]:
    candidates: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", None)  # PyInstaller one-file extraction dir
    if meipass:
        candidates.append(Path(meipass) / "tesseract" / "tesseract.exe")
        candidates.append(Path(meipass) / "tesseract" / "tesseract")
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        candidates.append(exe_dir / "tesseract" / "tesseract.exe")
    return candidates


def find_tesseract() -> str | None:
    env = os.environ.get("SNAP_OCR_TESSERACT")
    if env and Path(env).exists():
        return env
    for candidate in _bundled_candidates():
        if candidate.exists():
            return str(candidate)
    return shutil.which("tesseract")


def build_command(tesseract: str, image_path: str, language: str,
                  table_mode: bool = False) -> list[str]:
    cmd = [tesseract, image_path, "stdout", "-l", language, "--psm", "6"]
    if table_mode:
        # TSV output carries word positions, which table.py turns back
        # into rows and columns.
        cmd.append("tsv")
    return cmd


def run_ocr_on_file(image_path: str | Path, language: str = DEFAULT_LANGUAGE,
                    table_mode: bool = False) -> str:
    tesseract = find_tesseract()
    if not tesseract:
        raise TesseractNotFound(
            "Tesseract OCR was not found. The released Snap OCR .exe bundles "
            "it; if you run from source, install Tesseract with ben+eng data "
            "and make sure it is on PATH."
        )
    cmd = build_command(tesseract, str(image_path), language, table_mode)
    env = dict(os.environ)
    tessdata = Path(tesseract).parent / "tessdata"
    if tessdata.is_dir():
        env["TESSDATA_PREFIX"] = str(tessdata)
    try:
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=120, env=env,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OcrFailed(f"Could not run Tesseract: {exc}") from exc
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip().splitlines()
        raise OcrFailed(detail[0] if detail else "Tesseract failed.")
    if table_mode:
        return tsv_to_table(proc.stdout)
    return clean_ocr_text(proc.stdout)


def run_ocr_on_image(image, language: str = DEFAULT_LANGUAGE,
                     table_mode: bool = False) -> str:
    """OCR a PIL Image object via a temporary PNG."""
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
        tmp_path = tmp.name
    try:
        image.save(tmp_path, format="PNG")
        return run_ocr_on_file(tmp_path, language, table_mode)
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass
