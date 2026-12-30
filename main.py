"""Entry point for Holter ECG Viewer. Run from the project root."""

import argparse
import logging
import os
import sys
from pathlib import Path
from logging.handlers import RotatingFileHandler
from PyQt5.QtWidgets import QApplication
from frontend.main_window import MainWindow
from frontend.theme import setup_theme


def setup_logging():
    log_dir = (
        Path(os.environ.get("LOCALAPPDATA", Path.home())) / "HolterEcgViewer" / "logs"
    )
    log_dir.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if os.environ.get("HOLTER_DEBUG") == "1" else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(),
            RotatingFileHandler(
                log_dir / "viewer.log",
                maxBytes=2_000_000,
                backupCount=3,
                encoding="utf-8",
            ),
        ],
    )
    logging.getLogger(__name__).info("Log: %s", log_dir / "viewer.log")


def main():
    parser = argparse.ArgumentParser(description="Holter ECG Viewer")
    parser.add_argument("file", nargs="?", type=Path, help="File .bin để mở")
    parser.add_argument(
        "--raw", action="store_true", help="Debug: không áp dụng bộ lọc"
    )
    args = parser.parse_args()
    setup_logging()
    app = QApplication(sys.argv[:1])
    app.setApplicationName("Holter ECG Viewer")
    setup_theme(app)
    window = MainWindow(filtered=not args.raw)
    window.show()
    if args.file:
        window.load_path(args.file)
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
