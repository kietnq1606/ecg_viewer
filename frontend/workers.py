"""Background operations. GUI never blocks parsing or exporting large files."""

import logging
from PyQt5.QtCore import QThread, pyqtSignal
from backend.bin_parser import load_bin_file
from backend.pdf_exporter import export_pdf_report

log = logging.getLogger(__name__)


class LoadWorker(QThread):
    progress = pyqtSignal(int)
    result = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, path, parent=None):
        super().__init__(parent)
        self.path = path

    def run(self):
        try:
            self.result.emit(load_bin_file(self.path, self.progress.emit))
        except Exception as e:
            log.exception("Load failed")
            self.failed.emit(str(e))


class ExportWorker(QThread):
    progress = pyqtSignal(int)
    result = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, rec, path, filtered, window, parent=None):
        super().__init__(parent)
        self.rec = rec
        self.path = path
        self.filtered = filtered
        self.window = window

    def run(self):
        try:
            self.result.emit(
                export_pdf_report(
                    self.rec,
                    self.path,
                    filtered=self.filtered,
                    current_window=self.window,
                    progress_cb=self.progress.emit,
                )
            )
        except Exception as e:
            log.exception("PDF export failed")
            self.failed.emit(str(e))
