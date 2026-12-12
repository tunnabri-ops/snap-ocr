"""Capture history stored as JSON in the user's app-data folder."""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

MAX_ENTRIES = 20


def default_history_path() -> Path:
    if sys.platform.startswith("win"):
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share"))
    return base / "SnapOCR" / "history.json"


class HistoryStore:
    def __init__(self, path: Path | None = None, max_entries: int = MAX_ENTRIES):
        self.path = Path(path) if path else default_history_path()
        self.max_entries = max_entries

    def load(self) -> list[dict]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(data, list):
            return []
        return [e for e in data if isinstance(e, dict) and "text" in e]

    def add(self, text: str, source: str = "capture") -> list[dict]:
        entries = self.load()
        entries.insert(
            0,
            {
                "text": text,
                "source": source,
                "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            },
        )
        entries = entries[: self.max_entries]
        self._save(entries)
        return entries

    def clear(self) -> None:
        self._save([])

    def _save(self, entries: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entries, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)
