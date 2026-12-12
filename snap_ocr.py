"""Entry point used by PyInstaller to build SnapOCR.exe."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from snap_ocr.app import main

if __name__ == "__main__":
    main()
