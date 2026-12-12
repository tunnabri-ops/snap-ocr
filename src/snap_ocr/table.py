"""Turn Tesseract TSV output into tab-separated table text.

Tesseract's TSV mode reports every recognized word with its position on
the page. For account books, price lists and similar tables we group the
words back into rows and columns so the result pastes into Excel or
Google Sheets as real cells instead of one blob of text per line.

Column detection uses vertical whitespace: an x-range that no word in
any row covers, and that is wide enough, is treated as the gutter
between two columns. That works well for ordinary ruled or unruled
tables. A cell whose text runs into the next column's space, or a
header spanning several columns, can still merge columns — the output
is meant to be checked after pasting, not trusted blindly.
"""
from __future__ import annotations

import csv
import io
import statistics
from dataclasses import dataclass


@dataclass
class Word:
    text: str
    left: int
    top: int
    width: int
    height: int
    block: int
    par: int
    line: int

    @property
    def right(self) -> int:
        return self.left + self.width

    @property
    def center_x(self) -> float:
        return self.left + self.width / 2


def parse_tsv(tsv: str) -> list[Word]:
    """Extract words (level 5 rows) from Tesseract TSV output."""
    words: list[Word] = []
    reader = csv.DictReader(io.StringIO(tsv), delimiter="\t",
                            quoting=csv.QUOTE_NONE)
    if not reader.fieldnames or "level" not in reader.fieldnames:
        return words
    for row in reader:
        try:
            if int(row["level"]) != 5:
                continue
            text = (row.get("text") or "").strip()
            if not text:
                continue
            words.append(Word(
                text=text,
                left=int(row["left"]), top=int(row["top"]),
                width=int(row["width"]), height=int(row["height"]),
                block=int(row["block_num"]), par=int(row["par_num"]),
                line=int(row["line_num"]),
            ))
        except (TypeError, ValueError):
            continue  # skip malformed rows rather than losing the table
    return words


def _group_rows(words: list[Word]) -> list[list[Word]]:
    rows: dict[tuple[int, int, int], list[Word]] = {}
    for word in words:
        rows.setdefault((word.block, word.par, word.line), []).append(word)
    grouped = [sorted(row, key=lambda w: w.left) for row in rows.values()]
    grouped.sort(key=lambda row: min(w.top for w in row))
    return grouped


def _column_bounds(words: list[Word]) -> list[tuple[float, float]]:
    """Return (start, end) x-ranges for each detected column."""
    if not words:
        return []
    # A gutter narrower than roughly a character is just word spacing.
    median_height = statistics.median(w.height for w in words) or 1
    min_gutter = max(12.0, 0.8 * median_height)

    intervals = sorted((w.left, w.right) for w in words)
    merged: list[list[float]] = []
    for left, right in intervals:
        if merged and left <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], right)
        else:
            merged.append([float(left), float(right)])

    bounds: list[tuple[float, float]] = []
    start = merged[0][0]
    for (_, prev_right), (next_left, _) in zip(merged, merged[1:]):
        if next_left - prev_right >= min_gutter:
            bounds.append((start, prev_right))
            start = next_left
    bounds.append((start, merged[-1][1]))
    return bounds


def _column_index(word: Word, bounds: list[tuple[float, float]]) -> int:
    for index, (start, end) in enumerate(bounds):
        if start <= word.center_x <= end:
            return index
    # Center fell in a gutter (wide word); use the nearest column.
    return min(range(len(bounds)),
               key=lambda i: min(abs(word.center_x - bounds[i][0]),
                                 abs(word.center_x - bounds[i][1])))


def words_to_table(words: list[Word]) -> str:
    """Render positioned words as tab-separated rows."""
    if not words:
        return ""
    bounds = _column_bounds(words)
    lines = []
    for row in _group_rows(words):
        cells: list[list[str]] = [[] for _ in bounds]
        for word in row:
            cells[_column_index(word, bounds)].append(word.text)
        lines.append("\t".join(" ".join(cell) for cell in cells).rstrip())
    return "\n".join(lines)


def tsv_to_table(tsv: str) -> str:
    """Convert raw Tesseract TSV output to tab-separated text."""
    return words_to_table(parse_tsv(tsv))
