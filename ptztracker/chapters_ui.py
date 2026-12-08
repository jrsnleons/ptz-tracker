"""Sermon markers on the PC: the Chapters window, the Mark keys, and a chapter per ProPresenter presentation."""
import os
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import director, platform_paths
from .chapters import Chapters, fmt

DEFAULTS = {"from_propresenter": True}
STALE = 12 * 3600  # a saved session older than this is a past service: start empty


def session_path():
    return os.path.join(platform_paths.config_dir(), "chapters", "current.json")


class _PPNames(threading.Thread):
    """Polls ProPresenter's live presentation once a second; calls on_name(name) when it changes."""

    def __init__(self, address, on_name):
        super().__init__(daemon=True)
        self.pp = director.ProPresenter(address)
        self.on_name = on_name
        self.stopped = threading.Event()

    def run(self):
        last = None
        while not self.stopped.wait(1.0):
            cur = self.pp.slide_index()
            name = cur[1].strip() if cur and cur[1] else None
            if name and name != last:
                last = name
                self.on_name(name)

    def stop(self):
        self.stopped.set()


class ChaptersControl(QObject):
    pp_name = Signal(str)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        cfg = win.cfg.get("chapters")
        if not isinstance(cfg, dict):
            cfg = {}
        for k, v in DEFAULTS.items():
            cfg.setdefault(k, v)
        win.cfg["chapters"] = self.cfg = cfg
        self.ch = Chapters.load(session_path())
        last = max([self.ch.start or 0] + [t for t, _ in self.ch.marks])
        if last and time.time() - last > STALE:
            self.ch = Chapters()  # last service's marks: its text file is already saved
        self.window = None
        self.pp = None
        self.pp_name.connect(self._on_pp_name)
        self.timer = QTimer(self, interval=2000, timeout=self._tick)
        self.timer.start()

    # ---------------- marking
    def mark_now(self, title=""):
        if self.ch.mark(title):
            secs, name = self.ch.rows()[-1]  # marks are in time order; this one is the newest
            self.win.view.toast(f"Chapter {fmt(secs)} · {name}")
            self._changed()
            self._ensure_pp()

    def begin(self):
        self.ch.begin()
        self._changed()
        self._ensure_pp()
        self.win.view.toast("Chapters: stream start set to now")

    def new_service(self):
        self._save_text()
        self.ch = Chapters()
        self._changed()

    def _on_pp_name(self, name):
        if self.cfg["from_propresenter"] and (self.ch.start is not None or self.ch.marks):
            self.mark_now(name)

    def _ensure_pp(self):
        """Watches ProPresenter once a chapter session has started and an address is set."""
        addr = self.win.cfg["director"].get("propresenter", "")
        want = bool(addr and self.cfg["from_propresenter"] and (self.ch.start is not None or self.ch.marks))
        if want and (self.pp is None or self.pp.pp.base != director.ProPresenter(addr).base):
            self._stop_pp()
            self.pp = _PPNames(addr, self.pp_name.emit)
            self.pp.start()
        elif not want:
            self._stop_pp()

    def _stop_pp(self):
        if self.pp:
            self.pp.stop()
        self.pp = None

    def _tick(self):
        """OBS's stream start, when known, is the time base."""
        link = getattr(getattr(self.win, "obs", None), "link", None)
        start = getattr(link, "stream_start", None)
        if start and (self.ch.start is None or abs(self.ch.start - start) > 2):
            self.ch.start = start
            self._changed()
            self._ensure_pp()

    def _changed(self):
        try:
            self.ch.save(session_path())
            self._save_text()
        except OSError:
            pass
        if self.window is not None:
            self.window.refresh()

    def _save_text(self):
        """Today's YouTube text next to the session, so it is there even if nobody opens the window."""
        text = self.ch.youtube()
        if not text:
            return
        day = time.strftime("%Y-%m-%d", time.localtime(self.ch.start or time.time()))
        path = os.path.join(platform_paths.config_dir(), "chapters", f"{day}.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write(text + "\n")

    def shutdown(self):
        self.timer.stop()
        self._stop_pp()

    def open(self):
        if self.window is None:
            self.window = ChaptersWindow(self)
        self.window.refresh()
        self.window.show()
        self.window.raise_()
        self.window.activateWindow()


class ChaptersWindow(QWidget):
    def __init__(self, ctl):
        super().__init__(None, Qt.Window)
        from .widgets import label

        self.ctl = ctl
        self.setWindowTitle("Chapters")
        self.resize(560, 620)
        v = QVBoxLayout(self)
        v.setContentsMargins(16, 16, 16, 16)
        v.setSpacing(10)
        self.base = label("", "muted", wrap=True)
        v.addWidget(self.base)
        row = QHBoxLayout()
        b = ctl.win.binds
        start = QPushButton("Stream started now")
        start.setToolTip("Times count from now. With the OBS link on, OBS's own stream start is used instead.")
        start.clicked.connect(ctl.begin)
        self.mark_btn = QPushButton(f"Mark chapter  {b.short('chapter_mark')}".rstrip())
        self.mark_btn.clicked.connect(lambda: ctl.mark_now())
        self.sermon_btn = QPushButton(f"Sermon  {b.short('sermon_mark')}".rstrip())
        self.sermon_btn.clicked.connect(lambda: ctl.mark_now("Sermon"))
        for w in (start, self.mark_btn, self.sermon_btn):
            row.addWidget(w)
        v.addLayout(row)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Time", "Title"])
        self.table.verticalHeader().setVisible(False)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.itemChanged.connect(self._renamed)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        delete = QPushButton("Delete")
        delete.clicked.connect(self._delete)
        self.pp_check = QCheckBox("A chapter for each ProPresenter presentation (song titles)")
        self.pp_check.setChecked(ctl.cfg["from_propresenter"])
        self.pp_check.toggled.connect(self._pp_toggled)
        row.addWidget(delete)
        row.addWidget(self.pp_check, 1)
        v.addLayout(row)
        v.addWidget(label("For the YouTube description", "section"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setMaximumHeight(150)
        v.addWidget(self.preview)
        self.warn = label("", "keynote", wrap=True)
        v.addWidget(self.warn)
        row = QHBoxLayout()
        copy = QPushButton("Copy for YouTube")
        copy.clicked.connect(self._copy)
        save = QPushButton("Save as…")
        save.clicked.connect(self._save_as)
        new = QPushButton("New service")
        new.setToolTip("Clear the marks for the next service (today's text file is kept)")
        new.clicked.connect(self._new)
        row.addWidget(copy)
        row.addWidget(save)
        row.addStretch(1)
        row.addWidget(new)
        v.addLayout(row)

    def refresh(self):
        ch = self.ctl.ch
        link = getattr(getattr(self.ctl.win, "obs", None), "link", None)
        if getattr(link, "stream_start", None) and ch.start == link.stream_start:
            src = "OBS's stream"
        elif ch.start is not None:
            src = "the start you set"
        else:
            src = "the first mark"
        when = time.strftime("%H:%M:%S", time.localtime(ch.start)) if ch.start else "—"
        self.base.setText(f"Times count from {src} ({when}).")
        self.table.blockSignals(True)
        rows = ch.rows()
        self.table.setRowCount(len(rows))
        for i, (secs, title) in enumerate(rows):
            t = QTableWidgetItem(fmt(secs))
            t.setFlags(t.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 0, t)
            self.table.setItem(i, 1, QTableWidgetItem(title))
        self.table.blockSignals(False)
        self.table.scrollToBottom()
        self.preview.setPlainText(ch.youtube())
        self.warn.setText(ch.problems())

    def _renamed(self, item):
        if item.column() == 1 and 0 <= item.row() < len(self.ctl.ch.marks):
            self.ctl.ch.marks[item.row()][1] = item.text().strip() or f"Chapter {item.row() + 1}"
            self.ctl._changed()

    def _delete(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            if 0 <= r < len(self.ctl.ch.marks):
                del self.ctl.ch.marks[r]
        if rows:
            self.ctl._changed()

    def _pp_toggled(self, on):
        self.ctl.cfg["from_propresenter"] = bool(on)
        self.ctl._ensure_pp()
        self.ctl.win._save()

    def _copy(self):
        QGuiApplication.clipboard().setText(self.ctl.ch.youtube())
        self.ctl.win.statusBar().showMessage("Chapters copied: paste them into the YouTube description")

    def _save_as(self):
        path, _ = QFileDialog.getSaveFileName(self, "Save chapters", f"chapters-{time.strftime('%Y-%m-%d')}.txt", "Text (*.txt)")
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(self.ctl.ch.youtube() + "\n")

    def _new(self):
        if self.ctl.ch.marks and QMessageBox.question(self, "New service?", "Clear these chapter marks? Today's text file is kept.") != QMessageBox.Yes:
            return
        self.ctl.new_service()
