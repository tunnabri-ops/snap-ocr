"""Snap OCR desktop window (Tkinter).

Capture a screen region (button or Ctrl+Shift+T), OCR it in Bangla+English,
and copy the text to the clipboard automatically.
"""
from __future__ import annotations

import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .batch import (combined_text, filter_image_paths, run_batch,
                    write_combined, write_per_file)
from .capture import capture_region, upscale_for_ocr
from .geometry import clamp_region, region_from_drag
from .history import HistoryStore
from .ocr import LANGUAGES, OcrFailed, TesseractNotFound, run_ocr_on_file, run_ocr_on_image
from .textutil import looks_empty, word_count

HOTKEY = "<ctrl>+<shift>+t"


class RegionOverlay:
    """Fullscreen drag-to-select overlay. Calls on_done(region|None)."""

    def __init__(self, root: tk.Tk, on_done):
        self.root = root
        self.on_done = on_done
        self.start: tuple[int, int] | None = None
        self.rect_id: int | None = None

        self.win = tk.Toplevel(root)
        self.win.attributes("-fullscreen", True)
        self.win.attributes("-alpha", 0.35)
        self.win.configure(bg="black", cursor="crosshair")
        self.win.attributes("-topmost", True)

        self.canvas = tk.Canvas(self.win, bg="black", highlightthickness=0)
        self.canvas.pack(fill="both", expand=True)
        self.canvas.create_text(
            self.win.winfo_screenwidth() // 2, 40,
            text="Drag to select text  •  Esc to cancel",
            fill="white", font=("Segoe UI", 16, "bold"),
        )
        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._drag)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.win.bind("<Escape>", lambda _e: self._finish(None))
        self.win.focus_force()

    def _press(self, event):
        self.start = (event.x_root, event.y_root)
        self.rect_id = self.canvas.create_rectangle(
            event.x, event.y, event.x, event.y, outline="#00e5ff", width=2
        )

    def _drag(self, event):
        if self.start and self.rect_id is not None:
            x0 = self.start[0] - self.win.winfo_rootx()
            y0 = self.start[1] - self.win.winfo_rooty()
            self.canvas.coords(self.rect_id, x0, y0, event.x, event.y)

    def _release(self, event):
        if not self.start:
            self._finish(None)
            return
        region = region_from_drag(self.start[0], self.start[1], event.x_root, event.y_root)
        region = clamp_region(
            region, self.win.winfo_screenwidth(), self.win.winfo_screenheight()
        )
        self._finish(region if region.is_valid() else None)

    def _finish(self, region):
        self.win.destroy()
        # Let the overlay disappear before the screenshot is taken.
        self.root.after(200, lambda: self.on_done(region))


class SnapOcrApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.history = HistoryStore()
        root.title(f"Snap OCR {__version__} — Bangla + English screenshot to text")
        root.geometry("880x580")
        root.minsize(640, 420)

        top = ttk.Frame(root, padding=10)
        top.pack(fill="x")
        ttk.Button(top, text="Capture region  (Ctrl+Shift+T)",
                   command=self.start_capture).pack(side="left")
        ttk.Button(top, text="Open image…", command=self.open_image).pack(
            side="left", padx=6)
        self.batch_button = ttk.Button(top, text="Batch images…",
                                       command=self.open_batch)
        self.batch_button.pack(side="left")
        ttk.Label(top, text="Language:").pack(side="left", padx=(12, 4))
        self.language_var = tk.StringVar(value="Bangla + English")
        ttk.Combobox(top, textvariable=self.language_var, state="readonly",
                     values=list(LANGUAGES), width=17).pack(side="left")
        self.table_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(top, text="Table mode", variable=self.table_var).pack(
            side="left", padx=(12, 0))

        self.status = ttk.Label(root, text="Ready. Capture a region or open an image.",
                                padding=(10, 0))
        self.status.pack(fill="x")
        self.progress = ttk.Progressbar(root, mode="determinate")
        # Packed only while a batch is running.

        self.text = tk.Text(root, wrap="word", font=("Segoe UI", 12), undo=True)
        self.text.pack(fill="both", expand=True, padx=10, pady=8)

        actions = ttk.Frame(root, padding=(10, 0))
        actions.pack(fill="x")
        ttk.Button(actions, text="Copy", command=self.copy_text).pack(side="left")
        ttk.Button(actions, text="Save as .txt…", command=self.save_text).pack(
            side="left", padx=6)
        ttk.Button(actions, text="Clear", command=lambda: self._set_text("")).pack(
            side="left")
        self.save_all_button = ttk.Button(
            actions, text="Save batch to one .txt…",
            command=self.save_batch_combined, state="disabled")
        self.save_all_button.pack(side="left", padx=(18, 6))
        self.save_each_button = ttk.Button(
            actions, text="Save batch per-file…",
            command=self.save_batch_per_file, state="disabled")
        self.save_each_button.pack(side="left")
        self._batch_results = []

        ttk.Label(root, text="History (last 20 — click to load):",
                  padding=(10, 8, 10, 0)).pack(fill="x")
        self.history_box = tk.Listbox(root, height=5)
        self.history_box.pack(fill="x", padx=10, pady=(2, 10))
        self.history_box.bind("<<ListboxSelect>>", self._history_selected)
        self._refresh_history()
        self._start_hotkey()

    # -- actions ---------------------------------------------------------
    def start_capture(self):
        self.root.withdraw()
        RegionOverlay(self.root, self._capture_done)

    def _capture_done(self, region):
        self.root.deiconify()
        if region is None:
            self._set_status("Capture cancelled.")
            return
        self._set_status("Reading text…")
        language = LANGUAGES[self.language_var.get()]
        threading.Thread(target=self._ocr_region,
                         args=(region, language, self.table_var.get()),
                         daemon=True).start()

    def _ocr_region(self, region, language, table_mode):
        try:
            image = upscale_for_ocr(capture_region(region))
            text = run_ocr_on_image(image, language, table_mode)
        except (TesseractNotFound, OcrFailed) as exc:
            self.root.after(0, lambda: self._show_error(str(exc)))
            return
        except Exception as exc:  # capture backend failure
            self.root.after(0, lambda: self._show_error(f"Capture failed: {exc}"))
            return
        self.root.after(0, lambda: self._deliver(text, "capture"))

    def open_image(self):
        path = filedialog.askopenfilename(
            title="Open an image to OCR",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff"),
                       ("All files", "*.*")],
        )
        if not path:
            return
        self._set_status(f"Reading {Path(path).name}…")
        language = LANGUAGES[self.language_var.get()]
        threading.Thread(target=self._ocr_file,
                         args=(path, language, self.table_var.get()),
                         daemon=True).start()

    def _ocr_file(self, path, language, table_mode):
        try:
            text = run_ocr_on_file(path, language, table_mode)
        except (TesseractNotFound, OcrFailed) as exc:
            self.root.after(0, lambda: self._show_error(str(exc)))
            return
        self.root.after(0, lambda: self._deliver(text, "image"))

    def open_batch(self):
        paths = filedialog.askopenfilenames(
            title="Choose images to OCR",
            filetypes=[("Images", "*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff"),
                       ("All files", "*.*")],
        )
        paths = filter_image_paths(paths)
        if not paths:
            return
        language = LANGUAGES[self.language_var.get()]
        table_mode = self.table_var.get()
        self.batch_button.configure(state="disabled")
        self.progress.configure(maximum=len(paths), value=0)
        self.progress.pack(fill="x", padx=10, pady=(4, 0))
        self._set_status(f"Batch: 0/{len(paths)}…")
        threading.Thread(target=self._ocr_batch,
                         args=(paths, language, table_mode), daemon=True).start()

    def _ocr_batch(self, paths, language, table_mode):
        def progress(done, total, result):
            self.root.after(0, lambda: self._batch_progress(done, total, result))

        results = run_batch(
            paths,
            lambda path: run_ocr_on_file(path, language, table_mode),
            progress=progress,
        )
        self.root.after(0, lambda: self._batch_done(results))

    def _batch_progress(self, done, total, result):
        self.progress.configure(value=done)
        state = "done" if result.ok else "failed"
        self._set_status(f"Batch: {done}/{total} — {result.path.name} {state}")

    def _batch_done(self, results):
        self._batch_results = results
        self.progress.pack_forget()
        self.batch_button.configure(state="normal")
        self.save_all_button.configure(state="normal")
        self.save_each_button.configure(state="normal")
        self._set_text(combined_text(results))
        failed = sum(1 for r in results if not r.ok)
        message = f"Batch finished: {len(results) - failed}/{len(results)} read."
        if failed:
            message += f" {failed} failed — see the notes in the text."
        self._set_status(message)

    def save_batch_combined(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", filetypes=[("Text files", "*.txt")],
            initialfile="snap-ocr-batch.txt")
        if path:
            write_combined(self._batch_results, path)
            self._set_status(f"Saved batch to {path}")

    def save_batch_per_file(self):
        folder = filedialog.askdirectory(title="Folder for the .txt files")
        if folder:
            written = write_per_file(self._batch_results, folder)
            self._set_status(f"Saved {len(written)} .txt files to {folder}")

    def _deliver(self, text: str, source: str):
        if looks_empty(text):
            self._set_text(text)
            self._set_status("No readable text found — try a larger, sharper region.")
            return
        self._set_text(text)
        self.copy_text(announce=False)
        self.history.add(text, source)
        self._refresh_history()
        if "\t" in text:
            rows = len(text.splitlines())
            self._set_status(
                f"Done — {rows} table rows copied. Paste into Excel or Sheets.")
        else:
            self._set_status(f"Done — {word_count(text)} words copied to clipboard.")

    def copy_text(self, announce: bool = True):
        text = self.text.get("1.0", "end").strip()
        self.root.clipboard_clear()
        self.root.clipboard_append(text)
        self.root.update()
        if announce:
            self._set_status("Copied to clipboard.")

    def save_text(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".txt", filetypes=[("Text files", "*.txt")])
        if path:
            Path(path).write_text(self.text.get("1.0", "end").strip() + "\n",
                                  encoding="utf-8")
            self._set_status(f"Saved to {path}")

    # -- helpers ---------------------------------------------------------
    def _set_text(self, text: str):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", text)

    def _set_status(self, message: str):
        self.status.configure(text=message)

    def _show_error(self, message: str):
        self._set_status("Error.")
        messagebox.showerror("Snap OCR", message)

    def _refresh_history(self):
        self._entries = self.history.load()
        self.history_box.delete(0, "end")
        for entry in self._entries:
            first = entry["text"].splitlines()[0][:80] if entry["text"] else ""
            self.history_box.insert("end", f"{entry.get('at', '')[:16]}  {first}")

    def _history_selected(self, _event):
        selection = self.history_box.curselection()
        if selection and selection[0] < len(self._entries):
            self._set_text(self._entries[selection[0]]["text"])

    def _start_hotkey(self):
        try:
            from pynput import keyboard
        except Exception:
            return  # hotkey is a bonus; buttons always work

        def on_activate():
            self.root.after(0, self.start_capture)

        listener = keyboard.GlobalHotKeys({HOTKEY: on_activate})
        listener.daemon = True
        listener.start()


def main():
    root = tk.Tk()
    SnapOcrApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
