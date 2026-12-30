"""Application controller: file actions, scroll/navigation and worker lifecycle."""

import logging
import math
from pathlib import Path

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import (
    QMainWindow,
    QWidget,
    QFrame,
    QHBoxLayout,
    QVBoxLayout,
    QLabel,
    QPushButton,
    QScrollBar,
    QFileDialog,
    QProgressDialog,
    QMessageBox,
    QShortcut,
    QStackedWidget,
    QSizePolicy,
)

from backend.constants import ROW_SECONDS, VIEW_ROWS, EVENT_STYLES, HIGHLIGHT_KINDS
from .plot_geometry import visible_start_for_event
from backend.queries import format_time
from .ecg_canvas import EcgCanvas
from .workers import LoadWorker, ExportWorker

log = logging.getLogger(__name__)


class MainWindow(QMainWindow):
    def __init__(self, filtered=True):
        super().__init__()
        self.filtered = filtered
        self.recording = None
        self.event_index = None
        self.worker = None
        self.progress_dialog = None
        self.setWindowTitle("Holter ECG Viewer")
        self.resize(1280, 780)
        self.setMinimumSize(1120, 640)
        self._build()
        self._shortcuts()
        self._refresh()

    @staticmethod
    def _label(text="", name=""):
        label = QLabel(text)
        if name:
            label.setObjectName(name)
        return label

    @staticmethod
    def _button(text, callback, primary=False):
        button = QPushButton(text)
        if primary:
            button.setObjectName("primary")
        button.clicked.connect(callback)
        return button

    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        toolbar = QFrame()
        toolbar.setObjectName("toolbar")
        actions = QHBoxLayout(toolbar)
        actions.setContentsMargins(16, 12, 16, 12)
        actions.setSpacing(15)
        actions.addWidget(self._label("Holter ECG Viewer", "section"))
        self.open_button = self._button("Mở file .bin", self.open_file, True)
        actions.addWidget(self.open_button)
        self.file_label = self._label("Chưa mở file", "file")
        self.file_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        actions.addWidget(self.file_label, 1)
        self.details = self._label("", "muted")
        actions.addWidget(self.details)
        self.export_button = self._button("Lưu PDF", self.export_pdf)
        actions.addWidget(self.export_button)
        layout.addWidget(toolbar)

        content = QVBoxLayout()
        content.setContentsMargins(14, 12, 14, 9)
        content.setSpacing(8)
        layout.addLayout(content, 1)

        paper = QFrame()
        paper.setObjectName("paper")
        panel = QVBoxLayout(paper)
        panel.setContentsMargins(8, 7, 8, 3)
        panel.setSpacing(3)
        header = QHBoxLayout()
        header.setContentsMargins(8, 0, 8, 0)
        self.event_label = self._label("Bản ghi ECG", "section")
        header.addWidget(self.event_label)
        self.legends = []
        for kind in HIGHLIGHT_KINDS:
            style = EVENT_STYLES[kind]
            legend = self._label(f"▧  {style.label} ±{style.radius:g} s")
            legend.setStyleSheet(f"color:{style.boundary};font-size:11px;")
            header.addWidget(legend)
            self.legends.append(legend)
        header.addStretch(1)
        header.addWidget(self._label("500 Hz  ·  25 mm/s  ·  10 mm/mV", "muted"))
        panel.addLayout(header)

        self.canvas = EcgCanvas(filtered=self.filtered)
        self.canvas.scrollRows.connect(self._scroll)
        self.canvas.openRequested.connect(self.open_file)
        self.scroll = QScrollBar(Qt.Vertical)
        self.scroll.setPageStep(VIEW_ROWS)
        self.scroll.setSingleStep(1)
        self.scroll.valueChanged.connect(self._update_view)
        plot = QWidget()
        row = QHBoxLayout(plot)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(1)
        row.addWidget(self.canvas, 1)
        row.addWidget(self.scroll)
        self.stack = QStackedWidget()
        self.stack.addWidget(plot)
        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.setAlignment(Qt.AlignCenter)
        empty_title = self._label("Chưa mở bản ghi ECG", "section")
        empty_title.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_hint = self._label(
            "Chọn file .bin từ thiết bị Holter để bắt đầu.", "muted"
        )
        empty_hint.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_hint)
        self.empty_button = self._button("Mở file .bin", self.open_file, True)
        empty_layout.addWidget(self.empty_button, alignment=Qt.AlignCenter)
        self.stack.addWidget(empty)
        panel.addWidget(self.stack, 1)
        content.addWidget(paper, 1)

        nav = QHBoxLayout()
        self.previous_button = self._button(
            "‹  Sự kiện trước", lambda: self.navigate(-1)
        )
        self.next_button = self._button("Sự kiện tiếp  ›", lambda: self.navigate(1))
        self.nav_label = self._label("—", "muted")
        nav.addWidget(self.previous_button)
        nav.addWidget(self.nav_label)
        nav.addWidget(self.next_button)
        nav.addStretch(1)
        self.range_label = self._label("—", "muted")
        nav.addWidget(self.range_label)
        content.addLayout(nav)
        self.statusBar().setSizeGripEnabled(False)
        self.status = self._label("Sẵn sàng", "muted")
        self.statusBar().addPermanentWidget(self.status)
        self.statusBar().showMessage("Mở file .bin để xem bản ghi.")

    def _shortcuts(self):
        pairs = [
            ("Ctrl+O", self.open_file),
            ("Ctrl+P", self.export_pdf),
            ("[", lambda: self.navigate(-1)),
            ("]", lambda: self.navigate(1)),
            ("Up", lambda: self._scroll(-1)),
            ("Down", lambda: self._scroll(1)),
            ("PageUp", lambda: self._scroll(-VIEW_ROWS)),
            ("PageDown", lambda: self._scroll(VIEW_ROWS)),
            ("Home", lambda: self.scroll.setValue(0)),
            ("End", lambda: self.scroll.setValue(self.scroll.maximum())),
        ]
        self.shortcuts = []
        for key, action in pairs:
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(action)
            self.shortcuts.append(shortcut)

    def _refresh(self):
        rec = self.recording
        ready = rec is not None and self.worker is None
        self.open_button.setEnabled(self.worker is None)
        self.empty_button.setEnabled(self.worker is None)
        self.export_button.setEnabled(ready)
        for legend in self.legends:
            legend.setVisible(bool(rec and rec.events))
        self.stack.setCurrentIndex(0 if rec else 1)
        self.previous_button.setEnabled(
            ready and self.event_index is not None and self.event_index > 0
        )
        self.next_button.setEnabled(
            ready
            and self.event_index is not None
            and self.event_index < len(rec.events) - 1
        )
        if rec is None:
            return
        if self.event_index is None:
            self.event_label.setText("Bản ghi ECG")
            self.nav_label.setText("Không có sự kiện")
        else:
            event = rec.events[self.event_index]
            self.event_label.setText(
                f"{event.title} · {format_time(event.time_s, True)}"
            )
            self.nav_label.setText(f"{self.event_index + 1} / {len(rec.events)}")
        self._update_view()

    def _update_view(self, *_):
        if self.recording is None:
            return
        rec = self.recording
        start = self.scroll.value() * ROW_SECONDS
        end = min(rec.duration_s, start + VIEW_ROWS * ROW_SECONDS)
        self.canvas.set_view(self.scroll.value(), self.event_index)
        self.range_label.setText(
            f"{format_time(start)} – {format_time(end, True)} / {format_time(rec.duration_s, True)}"
        )
        parts = ["500 Hz"]
        if rec.gap_count:
            parts.append(f"{rec.gap_count} khoảng gián đoạn")
        if rec.unclosed_electrode_pause:
            parts.append("Chưa có mốc gắn lại")
        self.status.setText("   ·   ".join(parts))

    def _scroll(self, delta):
        if self.recording is not None:
            self.scroll.setValue(self.scroll.value() + delta)

    def navigate(self, delta):
        if self.worker is not None or not self.recording or self.event_index is None:
            return
        self.show_event(self.event_index + delta)

    def show_event(self, index):
        if not self.recording or not 0 <= index < len(self.recording.events):
            return
        self.event_index = index
        event = self.recording.events[index]
        row = visible_start_for_event(
            event.time_s,
            event.style.radius,
            ROW_SECONDS,
            VIEW_ROWS,
            math.ceil(self.recording.duration_s / ROW_SECONDS),
        )
        self.scroll.setValue(row)
        self._refresh()

    def open_file(self):
        if self.worker is not None:
            return
        path, _ = QFileDialog.getOpenFileName(
            self, "Mở bản ghi Holter", "", "Bản ghi Holter (*.bin);;Tất cả file (*)"
        )
        if path:
            self.load_path(path)

    def load_path(self, path):
        if self.worker is not None:
            return
        self._start_worker(
            LoadWorker(Path(path), self), "Đang đọc bản ghi ECG…", self._loaded
        )

    def _loaded(self, rec):
        self.recording = rec
        self.canvas.set_recording(rec)
        self.file_label.setText(rec.file_path.name)
        self.file_label.setToolTip(str(rec.file_path))
        self.details.setText(
            f"{format_time(rec.duration_s, True)}  ·  {len(rec.triggers)} cảm thấy bất thường  ·  {len(rec.electrode_events)} lỏng điện cực"
        )
        self.scroll.setRange(
            0, max(0, math.ceil(rec.duration_s / ROW_SECONDS) - VIEW_ROWS)
        )
        self.scroll.setValue(0)
        self.event_index = None
        if rec.events:
            self.show_event(0)
        self.statusBar().showMessage(
            f"Đã mở {rec.file_path.name} · Thời lượng {format_time(rec.duration_s, True)}"
        )
        self._refresh()

    def export_pdf(self):
        if self.recording is None or self.worker is not None:
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Lưu báo cáo PDF",
            str(self.recording.file_path.with_suffix(".pdf")),
            "PDF (*.pdf)",
        )
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        self.export_path(path)

    def export_path(self, path):
        if self.recording is None or self.worker is not None:
            return
        self._start_worker(
            ExportWorker(self.recording, Path(path), self.filtered, None, self),
            "Đang tạo báo cáo PDF…",
            self._exported,
        )

    def _exported(self, path):
        self.statusBar().showMessage(f"Đã lưu PDF: {Path(path).name}", 12000)

    def _start_worker(self, worker, title, callback):
        self.worker = worker
        self.progress_dialog = QProgressDialog(title, "", 0, 100, self)
        self.progress_dialog.setWindowTitle("Holter ECG Viewer")
        self.progress_dialog.setCancelButton(None)
        self.progress_dialog.setWindowModality(Qt.WindowModal)
        self.progress_dialog.setMinimumDuration(150)
        self.progress_dialog.setAutoClose(False)
        self.progress_dialog.setAutoReset(False)
        worker.progress.connect(self.progress_dialog.setValue)
        worker.result.connect(callback)
        worker.failed.connect(self._failed)
        worker.finished.connect(self._worker_finished)
        self._refresh()
        worker.start()

    def _failed(self, message):
        if self.progress_dialog:
            self.progress_dialog.hide()
        QMessageBox.warning(self, "Không thể hoàn thành", message)

    def _worker_finished(self):
        if self.progress_dialog:
            self.progress_dialog.close()
            self.progress_dialog.deleteLater()
            self.progress_dialog = None
        worker = self.worker
        self.worker = None
        if worker:
            worker.deleteLater()
        self._refresh()

    def closeEvent(self, event):
        if self.worker is not None:
            event.ignore()
            return
        super().closeEvent(event)
