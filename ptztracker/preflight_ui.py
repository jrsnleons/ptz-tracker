"""The Preflight dialog: runs preflight.run_checks off the GUI thread and lists the results."""
import threading

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from . import preflight
from .widgets import AMBER, DIM, INK2, OK, RED, dot_icon, label

COLOURS = {preflight.OK: OK, preflight.WARN: AMBER, preflight.FAIL: RED, preflight.SKIP: DIM}
SUMMARY = {
    preflight.OK: "All good. Ready for the service.",
    preflight.WARN: "Ready, with warnings below.",
    preflight.FAIL: "Not ready: fix the red rows.",
    preflight.SKIP: "Nothing to check.",
}


class _Relay(QObject):
    done = Signal(object)


class PreflightDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle("Preflight check")
        self.setMinimumWidth(560)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(12)
        self.summary = label("Checking…", "cardTitle")
        v.addWidget(self.summary)
        self.grid = QGridLayout()
        self.grid.setHorizontalSpacing(10)
        self.grid.setVerticalSpacing(8)
        v.addLayout(self.grid)
        row = QHBoxLayout()
        row.addStretch(1)
        self.again = QPushButton("Check again")
        self.again.clicked.connect(self.run)
        close = QPushButton("Close")
        close.clicked.connect(self.accept)
        row.addWidget(self.again)
        row.addWidget(close)
        v.addLayout(row)
        self._relay = _Relay()
        self._relay.done.connect(self.show_results)
        self.results = None

    def run(self):
        self.again.setEnabled(False)
        self.summary.setText("Checking…")
        snap = self.window._preflight_snapshot()

        def work():
            try:
                res = preflight.run_checks(snap, pp_version=self.window._pp_version)
            except Exception as e:  # never leave the dialog stuck on "Checking…"
                res = [preflight.Check("Preflight", preflight.FAIL, f"Check failed: {e}")]
            self._relay.done.emit(res)

        threading.Thread(target=work, daemon=True).start()

    def show_results(self, checks):
        self.results = checks
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        for i, c in enumerate(checks):
            dot = QLabel()
            dot.setPixmap(dot_icon(COLOURS[c.level]).pixmap(12, 12))
            name = QLabel(c.name)
            name.setStyleSheet("font-weight: 600;")
            detail = QLabel(c.detail)
            detail.setWordWrap(True)
            detail.setStyleSheet(f"color: {INK2};")
            self.grid.addWidget(dot, i, 0, Qt.AlignTop)
            self.grid.addWidget(name, i, 1, Qt.AlignTop)
            self.grid.addWidget(detail, i, 2)
        self.grid.setColumnStretch(2, 1)
        self.summary.setText(SUMMARY[preflight.worst(checks)])
        self.again.setEnabled(True)
