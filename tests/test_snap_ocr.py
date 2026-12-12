import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snap_ocr import ocr
from snap_ocr.batch import (combined_text, filter_image_paths, run_batch,
                            write_combined, write_per_file)
from snap_ocr.geometry import Region, clamp_region, region_from_drag
from snap_ocr.history import HistoryStore
from snap_ocr.table import parse_tsv, tsv_to_table
from snap_ocr.textutil import clean_ocr_text, looks_empty, word_count


# -- text cleanup -------------------------------------------------------
def test_clean_collapses_blank_lines():
    assert clean_ocr_text("a\n\n\n\nb\n") == "a\n\nb"


def test_clean_strips_form_feed_and_crlf():
    assert clean_ocr_text("hello\r\nworld\f") == "hello\nworld"


def test_clean_empty():
    assert clean_ocr_text("") == ""
    assert clean_ocr_text("\n\n  \n") == ""


def test_clean_keeps_bangla():
    assert clean_ocr_text("আমি বাংলায় গান গাই  \n") == "আমি বাংলায় গান গাই"


def test_word_count_and_looks_empty():
    assert word_count("one two  তিন") == 3
    assert looks_empty("... ---")
    assert not looks_empty("ক")
    assert not looks_empty("A")


# -- geometry -----------------------------------------------------------
def test_region_from_drag_any_direction():
    assert region_from_drag(100, 80, 20, 10) == Region(20, 10, 80, 70)
    assert region_from_drag(20, 10, 100, 80) == Region(20, 10, 80, 70)


def test_region_validity():
    assert Region(0, 0, 8, 8).is_valid()
    assert not Region(0, 0, 7, 100).is_valid()


def test_clamp_region():
    assert clamp_region(Region(-5, -5, 50, 50), 100, 100) == Region(0, 0, 45, 45)
    assert clamp_region(Region(90, 90, 50, 50), 100, 100) == Region(90, 90, 10, 10)
    assert clamp_region(Region(200, 200, 10, 10), 100, 100) == Region(100, 100, 0, 0)


def test_region_as_mss_monitor():
    assert Region(1, 2, 3, 4).as_mss_monitor() == {
        "left": 1, "top": 2, "width": 3, "height": 4}


# -- history ------------------------------------------------------------
def test_history_add_load_newest_first(tmp_path):
    store = HistoryStore(tmp_path / "h.json")
    store.add("first")
    store.add("second", source="image")
    entries = store.load()
    assert [e["text"] for e in entries] == ["second", "first"]
    assert entries[0]["source"] == "image"
    assert entries[0]["at"]


def test_history_caps_entries(tmp_path):
    store = HistoryStore(tmp_path / "h.json", max_entries=3)
    for i in range(5):
        store.add(f"t{i}")
    assert [e["text"] for e in store.load()] == ["t4", "t3", "t2"]


def test_history_corrupt_file(tmp_path):
    path = tmp_path / "h.json"
    path.write_text("not json", encoding="utf-8")
    assert HistoryStore(path).load() == []
    path.write_text(json.dumps({"a": 1}), encoding="utf-8")
    assert HistoryStore(path).load() == []


def test_history_clear(tmp_path):
    store = HistoryStore(tmp_path / "h.json")
    store.add("x")
    store.clear()
    assert store.load() == []


# -- ocr runner ---------------------------------------------------------
def test_build_command():
    cmd = ocr.build_command("tesseract", "img.png", "ben+eng")
    assert cmd[:2] == ["tesseract", "img.png"]
    assert "ben+eng" in cmd and "stdout" in cmd


def test_run_ocr_missing_tesseract():
    with mock.patch.object(ocr, "find_tesseract", return_value=None):
        try:
            ocr.run_ocr_on_file("whatever.png")
        except ocr.TesseractNotFound:
            pass
        else:
            raise AssertionError("expected TesseractNotFound")


def test_run_ocr_success_cleans_output():
    fake = mock.Mock(returncode=0, stdout="হ্যালো\n\n\nworld\f", stderr="")
    with mock.patch.object(ocr, "find_tesseract", return_value="tesseract"), \
         mock.patch.object(ocr.subprocess, "run", return_value=fake) as run:
        assert ocr.run_ocr_on_file("img.png") == "হ্যালো\n\nworld"
        args = run.call_args[0][0]
        assert "-l" in args and "ben+eng" in args


def test_run_ocr_failure_raises():
    fake = mock.Mock(returncode=1, stdout="", stderr="Error: bad image\nmore")
    with mock.patch.object(ocr, "find_tesseract", return_value="tesseract"), \
         mock.patch.object(ocr.subprocess, "run", return_value=fake):
        try:
            ocr.run_ocr_on_file("img.png")
        except ocr.OcrFailed as exc:
            assert "bad image" in str(exc)
        else:
            raise AssertionError("expected OcrFailed")


# -- table mode ---------------------------------------------------------
TSV_HEADER = ("level\tpage_num\tblock_num\tpar_num\tline_num\tword_num"
              "\tleft\ttop\twidth\theight\tconf\ttext")


def _tsv(rows):
    """rows: list of (line, [(text, left, width), ...]) with height 20."""
    lines = [TSV_HEADER, "1\t1\t0\t0\t0\t0\t0\t0\t600\t400\t-1\t"]
    for line_no, words in rows:
        top = 10 + (line_no - 1) * 40
        lines.append(f"4\t1\t1\t1\t{line_no}\t0\t10\t{top}\t500\t20\t-1\t")
        for word_no, (text, left, width) in enumerate(words, start=1):
            lines.append(
                f"5\t1\t1\t1\t{line_no}\t{word_no}\t{left}\t{top}"
                f"\t{width}\t20\t95\t{text}")
    return "\n".join(lines)


def test_tsv_to_table_three_columns():
    tsv = _tsv([
        (1, [("Name", 10, 55), ("Qty", 300, 35), ("Price", 420, 50)]),
        (2, [("Rice", 10, 45), ("5", 305, 12), ("250", 425, 35)]),
        (3, [("Sugar", 10, 55), ("1", 305, 12), ("95", 425, 25)]),
    ])
    assert tsv_to_table(tsv) == "Name\tQty\tPrice\nRice\t5\t250\nSugar\t1\t95"


def test_tsv_to_table_multi_word_cell():
    tsv = _tsv([
        (1, [("Soybean", 10, 80), ("oil", 100, 30), ("2", 305, 12),
             ("180", 425, 35)]),
        (2, [("Rice", 10, 45), ("5", 305, 12), ("250", 425, 35)]),
    ])
    assert tsv_to_table(tsv) == "Soybean oil\t2\t180\nRice\t5\t250"


def test_tsv_to_table_missing_middle_cell_stays_empty():
    tsv = _tsv([
        (1, [("Name", 10, 55), ("Qty", 300, 35), ("Price", 420, 50)]),
        (2, [("Salt", 10, 40), ("30", 425, 25)]),
    ])
    assert tsv_to_table(tsv) == "Name\tQty\tPrice\nSalt\t\t30"


def test_tsv_to_table_single_column_is_plain_lines():
    tsv = _tsv([
        (1, [("hello", 10, 55), ("world", 75, 55)]),
        (2, [("second", 10, 65), ("line", 85, 40)]),
    ])
    assert tsv_to_table(tsv) == "hello world\nsecond line"


def test_tsv_to_table_bangla():
    tsv = _tsv([
        (1, [("নাম", 10, 40), ("টাকা", 300, 45)]),
        (2, [("রহিম", 10, 50), ("৫০০", 300, 40)]),
    ])
    assert tsv_to_table(tsv) == "নাম\tটাকা\nরহিম\t৫০০"


def test_tsv_empty_and_garbage():
    assert tsv_to_table("") == ""
    assert tsv_to_table("not a tsv at all") == ""
    assert tsv_to_table(TSV_HEADER + "\n") == ""
    assert parse_tsv(TSV_HEADER + "\n5\t1\t1\t1\t1\t1\tX\tY\tZ\tW\t-1\tbad") == []


def test_build_command_table_mode():
    cmd = ocr.build_command("tesseract", "img.png", "ben+eng", table_mode=True)
    assert cmd[-1] == "tsv"
    assert "tsv" not in ocr.build_command("tesseract", "img.png", "ben+eng")


def test_run_ocr_table_mode_converts_tsv():
    tsv = _tsv([(1, [("Rice", 10, 45), ("250", 425, 35)])])
    fake = mock.Mock(returncode=0, stdout=tsv, stderr="")
    with mock.patch.object(ocr, "find_tesseract", return_value="tesseract"), \
         mock.patch.object(ocr.subprocess, "run", return_value=fake) as run:
        assert ocr.run_ocr_on_file("img.png", table_mode=True) == "Rice\t250"
        assert run.call_args[0][0][-1] == "tsv"


# -- batch --------------------------------------------------------------
def test_filter_image_paths():
    paths = ["a.png", "b.txt", "c.JPG", "d", "e.webp"]
    assert [p.name for p in filter_image_paths(paths)] == ["a.png", "c.JPG", "e.webp"]


def test_run_batch_collects_errors_and_progress():
    def fake_ocr(path):
        if path.name == "bad.png":
            raise RuntimeError("unreadable")
        return f"text of {path.name}"

    seen = []
    results = run_batch(["one.png", "bad.png", "two.png"], fake_ocr,
                        progress=lambda d, t, r: seen.append((d, t, r.path.name)))
    assert [r.ok for r in results] == [True, False, True]
    assert results[0].text == "text of one.png"
    assert "unreadable" in results[1].error
    assert seen == [(1, 3, "one.png"), (2, 3, "bad.png"), (3, 3, "two.png")]


def test_combined_text_sections_and_errors():
    results = run_batch(["a.png", "b.png"],
                        lambda p: "hello" if p.name == "a.png"
                        else (_ for _ in ()).throw(ValueError("nope")))
    text = combined_text(results)
    assert "=== a.png ===\nhello" in text
    assert "=== b.png ===\n[Could not read: nope]" in text


def test_write_combined(tmp_path):
    results = run_batch(["a.png"], lambda p: "hello")
    out = write_combined(results, tmp_path / "all.txt")
    assert out.read_text(encoding="utf-8") == "=== a.png ===\nhello\n"


def test_write_per_file_skips_failures_and_avoids_overwrite(tmp_path):
    (tmp_path / "a.txt").write_text("existing", encoding="utf-8")
    results = run_batch(
        ["x/a.png", "y/a.png", "bad.png"],
        lambda p: (_ for _ in ()).throw(RuntimeError("bad"))
        if p.name == "bad.png" else f"from {p.parent.name}")
    written = write_per_file(results, tmp_path)
    assert [p.name for p in written] == ["a (2).txt", "a (3).txt"]
    assert written[0].read_text(encoding="utf-8") == "from x\n"
    assert written[1].read_text(encoding="utf-8") == "from y\n"
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "existing"
