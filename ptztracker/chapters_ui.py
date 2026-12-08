"""Sermon markers on the PC: the Chapters window, the Mark keys, and a chapter per ProPresenter presentation."""
import os
import threading
import time

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QGuiApplication, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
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

from . import director, keys, platform_paths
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
        link = getattr(getattr(self.win, "links", None), "link", None)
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
        from .widgets import INK3, LINE, MONO_FONT, RAISED, TILE, Switch, label, nofocus

        self.ctl = ctl
        self.setWindowTitle("Chapters")
        self.resize(560, 660)
        v = QVBoxLayout(self)
        v.setContentsMargins(20, 18, 20, 16)
        v.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(label("Chapters", "cardTitle"))
        head.addStretch(1)
        start = nofocus(QPushButton("Stream started now"))
        start.setObjectName("link")
        start.setToolTip("Times count from now. With OBS set up in Settings → Switcher, OBS's own stream start is used instead.")
        start.clicked.connect(ctl.begin)
        head.addWidget(start)
        v.addLayout(head)
        self.base = label("", "hint", wrap=True)
        v.addWidget(self.base)

        # marking: the keys work here too, not only in the main window
        b = ctl.win.binds
        row = QHBoxLayout()
        row.setSpacing(8)
        self.mark_btn = nofocus(QPushButton(f"Mark chapter   {b.short('chapter_mark')}".rstrip()))
        self.mark_btn.setObjectName("primary")
        self.mark_btn.setMinimumHeight(44)
        self.mark_btn.clicked.connect(lambda: ctl.mark_now())
        self.sermon_btn = nofocus(QPushButton(f"Sermon   {b.short('sermon_mark')}".rstrip()))
        self.sermon_btn.setObjectName("pillbtn")
        self.sermon_btn.setStyleSheet("border-radius: 12px;")  # pairs with the primary button beside it
        self.sermon_btn.setMinimumHeight(44)
        self.sermon_btn.clicked.connect(lambda: ctl.mark_now("Sermon"))
        row.addWidget(self.mark_btn, 1)
        row.addWidget(self.sermon_btn, 1)
        v.addLayout(row)
        for action, slot in (("chapter_mark", lambda: ctl.mark_now()), ("sermon_mark", lambda: ctl.mark_now("Sermon"))):
            for code in [c for c in b.keys.get(action, []) if c]:
                QShortcut(QKeySequence(keys.key_text(code)), self, slot)

        v.addSpacing(6)
        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Time", "Title (double-click to rename)"])
        self.table.verticalHeader().setVisible(False)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        hh = self.table.horizontalHeader()
        hh.setDefaultAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        hh.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        hh.setSectionResizeMode(1, QHeaderView.Stretch)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setFocusPolicy(Qt.ClickFocus)  # no focus box on the first cell when the window opens
        self.table.setStyleSheet(
            f"QTableWidget {{ background: {TILE}; border: 0; border-radius: 12px; }}"
            f"QTableWidget::item {{ padding: 0 10px; border-bottom: 1px solid {LINE}; }}"
            f"QTableWidget::item:selected {{ background: {RAISED}; }}"
            f"QHeaderView::section {{ background: {TILE}; color: {INK3}; border: 0; padding: 8px 10px; font-size: 12px; }}"
            f"QTableCornerButton::section {{ background: {TILE}; border: 0; }}")
        self.table.itemChanged.connect(self._renamed)
        self._mono = QFont(MONO_FONT)
        self._mono.setStyleHint(QFont.Monospace)
        v.addWidget(self.table, 1)
        self.empty = label("No chapters yet. Press Mark chapter, or wait for the first ProPresenter presentation after the stream starts.", "hint", wrap=True)
        v.addWidget(self.empty)
        row = QHBoxLayout()
        delete = nofocus(QPushButton("Delete selected"))
        delete.setObjectName("link")
        delete.clicked.connect(self._delete)
        self.pp_check = nofocus(Switch("Song titles from ProPresenter"))  # Space or F3 here must never flip it
        self.pp_check.setToolTip("Each new ProPresenter presentation becomes a chapter")
        self.pp_check.setChecked(ctl.cfg["from_propresenter"])
        self.pp_check.toggled.connect(self._pp_toggled)
        row.addWidget(delete)
        row.addStretch(1)
        row.addWidget(self.pp_check)
        v.addLayout(row)

        v.addSpacing(6)
        v.addWidget(label("For the YouTube description", "section"))
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setStyleSheet(f'QPlainTextEdit {{ font-family: "{MONO_FONT}", monospace; font-size: 13px; }}')
        self.preview.setMaximumHeight(140)
        v.addWidget(self.preview)
        self.warn = label("", "keynote", wrap=True)
        v.addWidget(self.warn)
        row = QHBoxLayout()
        row.setSpacing(8)
        copy = nofocus(QPushButton("Copy for YouTube"))
        copy.setObjectName("pillbtn")
        copy.clicked.connect(self._copy)
        save = nofocus(QPushButton("Save as…"))
        save.setObjectName("pillbtn")
        save.clicked.connect(self._save_as)
        new = nofocus(QPushButton("New service…"))
        new.setObjectName("link")
        new.setToolTip("Clear the marks for the next service (today's text file is kept)")
        new.clicked.connect(self._new)
        row.addWidget(copy)
        row.addWidget(save)
        row.addStretch(1)
        row.addWidget(new)
        v.addLayout(row)

    def refresh(self):
        ch = self.ctl.ch
        link = getattr(getattr(self.ctl.win, "links", None), "link", None)
        if getattr(link, "stream_start", None) and ch.start == link.stream_start:
            src = "OBS's stream"
        elif ch.start is not None:
            src = "the start you set"
        else:
            src = "the first mark"
        when = time.strftime("%H:%M:%S", time.localtime(ch.start)) if ch.start else ""
        self.base.setText(f"Times count from {src}" + (f", {when}" if when else ""))
        self.table.blockSignals(True)
        rows = ch.rows()
        self.table.setRowCount(len(rows))
        for i, (secs, title) in enumerate(rows):
            t = QTableWidgetItem(fmt(secs))
            t.setFont(self._mono)
            t.setFlags(t.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(i, 0, t)
            self.table.setItem(i, 1, QTableWidgetItem(title))
        self.table.blockSignals(False)
        self.table.scrollToBottom()
        self.empty.setVisible(not rows)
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
