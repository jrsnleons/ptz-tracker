"""The Preflight dialog: runs preflight.run_checks off the GUI thread and lists the results."""
import threading
import time

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QDialog, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from . import preflight
from .widgets import AMBER, DIM, INK2, OK, RED, dot_icon, label, nofocus

COLOURS = {preflight.OK: OK, preflight.WARN: AMBER, preflight.FAIL: RED, preflight.SKIP: DIM}
SUMMARY = {
    preflight.OK: "Ready for the service",
    preflight.WARN: "Ready, with warnings",
    preflight.FAIL: "Not ready: fix the red rows",
    preflight.SKIP: "Nothing to check",
}


class _Relay(QObject):
    done = Signal(object)


class PreflightDialog(QDialog):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle("Preflight check")
        self.setMinimumWidth(580)
        v = QVBoxLayout(self)
        v.setContentsMargins(22, 20, 22, 18)
        v.setSpacing(6)
        self.summary = label("Checking…", "cardTitle")
        v.addWidget(self.summary)
        self.when = label("", "hint")
        v.addWidget(self.when)
        v.addSpacing(10)
        self.rows = QWidget()
        self.grid = QGridLayout(self.rows)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(10)
        v.addWidget(self.rows)
        v.addSpacing(14)
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch(1)
        self.again = nofocus(QPushButton("Check again"))
        self.again.setObjectName("pillbtn")
        self.again.setStyleSheet("border-radius: 12px;")  # pairs with the primary Close
        self.again.clicked.connect(self.run)
        close = QPushButton("Close")
        close.setObjectName("primary")
        close.setMinimumWidth(110)
        close.setDefault(True)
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
        self.when.setText("The network checks take a few seconds")
        self.rows.setEnabled(False)  # last results stay, dimmed, until the new ones arrive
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
            name.setMinimumWidth(150)
            detail = QLabel(c.detail)
            detail.setWordWrap(True)
            detail.setStyleSheet(f"color: {INK2};")
            dot.setFixedSize(12, 20)  # 20 = one text line, so the dot sits on the first line
            self.grid.addWidget(dot, i, 0, Qt.AlignTop)
            self.grid.addWidget(name, i, 1, Qt.AlignTop)
            self.grid.addWidget(detail, i, 2)
        self.grid.setColumnStretch(2, 1)
        self.summary.setText(SUMMARY[preflight.worst(checks)])
        self.when.setText("Checked at " + time.strftime("%H:%M:%S"))
        self.rows.setEnabled(True)
        self.again.setEnabled(True)
