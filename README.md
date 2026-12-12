# Snap OCR

Screenshot-to-text for Windows, with Bangla and English OCR.

Press **Ctrl+Shift+T** (or click *Capture region*), drag over any text on
your screen, and the recognized text is copied to your clipboard. You can
also open an existing image file and OCR that instead. The last 20 results
are kept in a small history list.

## Download

Grab `SnapOCR.exe` from the
[latest release](https://github.com/tunnabri-ops/snap-ocr/releases/latest)
and run it. No installation and no separate OCR setup — Tesseract and the
Bangla/English language data are bundled into the exe.

Windows may show a SmartScreen warning because the exe is not code-signed.
Choose *More info → Run anyway* if you trust the download.

## Using it

1. Click **Capture region** or press **Ctrl+Shift+T** from anywhere.
2. Drag a box around the text. Press **Esc** to cancel.
3. The text appears in the window and is already on your clipboard —
   just paste it where you need it.
4. Edit it if needed, then **Copy** again or **Save as .txt**.

The language selector switches between Bangla + English (default),
English only, and Bangla only. Mixed text usually works best with the
default.

## Notes and limits

- OCR quality depends on the source. Clear, large text on a plain
  background works well; tiny or blurry text, handwriting, and busy
  backgrounds will produce mistakes.
- Region capture is most reliable on the primary display at 100% display
  scaling. With multiple monitors or scaling above 100%, the selected box
  may be offset.
- History is stored locally at `%APPDATA%\SnapOCR\history.json`.
  Nothing is uploaded anywhere; OCR runs fully offline.

## Running from source

```powershell
pip install -r requirements.txt
python snap_ocr.py
```

From source you need [Tesseract](https://github.com/UB-Mannheim/tesseract)
installed with the `ben` and `eng` language data, available on `PATH`
(or point `SNAP_OCR_TESSERACT` at `tesseract.exe`).

Tests for the non-GUI logic:

```powershell
python -m pytest tests -q
```

## How the exe is built

The GitHub Actions workflow in `.github/workflows/build-release.yml` runs
the tests on a Windows runner, downloads Tesseract plus the `ben`/`eng`
language data, bundles everything with PyInstaller into a single
`SnapOCR.exe`, and publishes it as a release asset.

## License

MIT. OCR is powered by [Tesseract](https://github.com/tesseract-ocr/tesseract)
(Apache-2.0).
