import json
import sys
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from snap_ocr import ocr
from snap_ocr.geometry import Region, clamp_region, region_from_drag
from snap_ocr.history import HistoryStore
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
