"""Program monitor: a second NDI source (e.g. the switcher's program feed) in a small resizable window.

Separate from the tracker's source: its own low-bandwidth receiver (the main window's finder is shared), a 25 fps poll that only paints the newest
frame (older ones are dropped by LatestFrame). It never touches the worker, so tracking is not slowed.
"""
import threading

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QComboBox, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .sources import NDISource
from .widgets import nofocus


class MonitorWindow(QWidget):
    def __init__(self, cfg, finder, parent=None):
        super().__init__(parent, Qt.Window)
        self.setWindowTitle("Program monitor")
        self.resize(480, 300)
        self.cfg = cfg
        self.finder = finder  # shared: a second finder in one process saw no sources
        self.source = None
        self._pending = None  # NDISource being opened on a thread (the lookup can wait seconds)
        self._err = ""
        v = QVBoxLayout(self)
        row = QHBoxLayout()
        self.combo = QComboBox()
        self.combo.setEditable(True)
        self.combo.setFocusPolicy(Qt.ClickFocus)
        self.combo.setCurrentText(cfg["monitor_ndi"])
        refresh = nofocus(QPushButton("↻"))
        refresh.setToolTip("Look for NDI sources")
        refresh.clicked.connect(self.refresh)
        go = nofocus(QPushButton("Show"))
        go.clicked.connect(self.start)
        row.addWidget(self.combo, 1)
        row.addWidget(refresh)
        row.addWidget(go)
        v.addLayout(row)
        self.pic = QLabel("Pick a source and press Show")
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setMinimumSize(160, 90)
        self.pic.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Ignored)  # a pixmap must not pin the window size
        self.pic.setObjectName("monitor")
        v.addWidget(self.pic, 1)
        self.timer = QTimer(self, interval=40, timeout=self._tick)
        self.timer.start()
        self.refresh()
        QTimer.singleShot(1500, self.refresh)  # NDI discovery needs ~0.5 s; the first list is often empty
        if cfg["monitor_ndi"]:
            self.start()

    def refresh(self):
        cur = self.combo.currentText()
        self.combo.clear()
        self.combo.addItems(self.finder.names())
        self.combo.setCurrentText(cur)

    def start(self):
        name = self.combo.currentText().strip()
        self.cfg["monitor_ndi"] = name
        self._close_source()
        if not name:
            return
        self.pic.setText(f"Connecting to {name}…")

        def open_():
            try:
                self._pending = NDISource(self.finder, name)  # lowest bandwidth by default
            except Exception as ex:
                self._err = str(ex)

        self._err = ""
        threading.Thread(target=open_, daemon=True).start()

    def _tick(self):
        if self._pending is not None:
            self.source, self._pending = self._pending, None
        if self._err:
            self.pic.setText(self._err)
            self._err = ""
        if self.source is None:
            return
        f, _t = self.source.read(0)
        if f is None:
            return
        h, w = f.shape[:2]
        img = QImage(f.data, w, h, f.strides[0], QImage.Format_BGR888)
        self.pic.setPixmap(QPixmap.fromImage(img).scaled(self.pic.size(), Qt.KeepAspectRatio, Qt.FastTransformation))

    def _close_source(self):
        if self.source is not None:
            self.source.close()
            self.source = None
        self.pic.clear()

    def closeEvent(self, e):
        self.timer.stop()
        self._close_source()
        super().closeEvent(e)
