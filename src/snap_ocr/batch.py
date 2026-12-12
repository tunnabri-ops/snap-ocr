"""Batch OCR: run the recognizer over many image files at once.

The GUI supplies the actual OCR function; everything here is plain
logic so it can be tested without Tesseract or a window. One bad file
never stops the batch — its error is recorded and the rest continue.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Iterable, Optional

IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".tif", ".tiff"}


@dataclass
class BatchResult:
    path: Path
    text: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return not self.error


def filter_image_paths(paths: Iterable[str | Path]) -> list[Path]:
    """Keep only files with an image extension, preserving order."""
    return [Path(p) for p in paths
            if Path(p).suffix.lower() in IMAGE_EXTENSIONS]


def run_batch(paths: Iterable[str | Path],
              ocr_fn: Callable[[Path], str],
              progress: Optional[Callable[[int, int, BatchResult], None]] = None,
              ) -> list[BatchResult]:
    """OCR each path in order, reporting progress after every file."""
    todo = [Path(p) for p in paths]
    results: list[BatchResult] = []
    for index, path in enumerate(todo, start=1):
        try:
            result = BatchResult(path=path, text=ocr_fn(path))
        except Exception as exc:  # one unreadable file must not kill the batch
            result = BatchResult(path=path, error=str(exc))
        results.append(result)
        if progress is not None:
            progress(index, len(todo), result)
    return results


def combined_text(results: list[BatchResult]) -> str:
    """All results in one document, each under its file name."""
    sections = []
    for result in results:
        body = result.text if result.ok else f"[Could not read: {result.error}]"
        sections.append(f"=== {result.path.name} ===\n{body}")
    return "\n\n".join(sections)


def write_combined(results: list[BatchResult], out_path: str | Path) -> Path:
    out_path = Path(out_path)
    out_path.write_text(combined_text(results) + "\n", encoding="utf-8")
    return out_path


def write_per_file(results: list[BatchResult],
                   out_dir: str | Path) -> list[Path]:
    """Write one <name>.txt per successful file; returns written paths.

    Files that failed are skipped. If two inputs share a name, later
    ones get a numeric suffix instead of overwriting earlier output.
    """
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    used: set[str] = set()
    for result in results:
        if not result.ok:
            continue
        name = result.path.stem + ".txt"
        counter = 2
        while name.lower() in used or (out_dir / name).exists():
            name = f"{result.path.stem} ({counter}).txt"
            counter += 1
        used.add(name.lower())
        target = out_dir / name
        target.write_text(result.text + "\n", encoding="utf-8")
        written.append(target)
    return written
