"""The PC side of the OBS tally: Settings → OBS, and the link's state relayed onto the Qt thread."""
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QComboBox, QLineEdit, QVBoxLayout, QWidget

from . import obs_link


class OBSControl(QObject):
    status = Signal(bool, str)
    tally = Signal(object, str)  # True / False / None, program scene
    inputs = Signal(list)

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        cfg = win.cfg.get("obs")
        if not isinstance(cfg, dict):
            cfg = {}
        for k, v in obs_link.DEFAULTS.items():
            cfg.setdefault(k, v)
        win.cfg["obs"] = self.cfg = cfg
        self.link = None
        self.connected = False
        self.detail = "Off"
        self.on_program = None  # True / False while connected with a source picked, else None
        self.status.connect(self._on_status)
        self.tally.connect(self._on_tally)
        self.inputs.connect(self._on_inputs)
        self._tab = None

    # ---------------- link lifecycle
    def start(self):
        self.stop()
        if not (self.cfg["enabled"] and self.cfg["address"].strip()):
            self.detail = "Off" if not self.cfg["enabled"] else "No OBS address set"
            self._refresh_tab()
            return
        self.detail = "Connecting…"
        self.link = obs_link.OBSLink(self.cfg["address"], self.cfg["password"], self.cfg["source"],
                                     self.status.emit, self.tally.emit, self.inputs.emit)
        self.link.start()
        self._refresh_tab()

    def stop(self):
        if self.link:
            self.link.stop()
        self.link = None
        self.connected = False
        if self.on_program is not None:
            self.on_program = None
            self.win._update_tally()

    def shutdown(self):
        self.stop()

    def status_dict(self):
        """For the preflight check."""
        return {"enabled": bool(self.cfg["enabled"]), "connected": self.connected, "detail": self.detail}

    def _on_status(self, connected, detail):
        self.connected, self.detail = connected, detail
        self._refresh_tab()

    def _on_tally(self, on, scene):
        self.on_program = on
        self.win._update_tally()

    def _on_inputs(self, names):
        if self._tab is None:
            return
        cur = self.cfg["source"]
        self.source_box.blockSignals(True)
        self.source_box.clear()
        self.source_box.addItems(names)
        if cur and cur not in names:
            self.source_box.addItem(cur)
        self.source_box.setCurrentText(cur)
        self.source_box.blockSignals(False)

    # ---------------- settings tab
    def tab(self):
        from .widgets import Switch, label, setting

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 16, 4, 4)
        v.setSpacing(14)
        self.enable = Switch("Show OBS's program as the tally on the video")
        self.enable.setChecked(self.cfg["enabled"])
        self.enable.toggled.connect(self._set_enabled)
        v.addWidget(setting("OBS tally", "Reads which scene OBS has on program. It never changes anything in OBS.", self.enable))
        self.addr = QLineEdit(self.cfg["address"])
        self.addr.setPlaceholderText("192.168.254.50:4455")
        self.addr.editingFinished.connect(self._fields_changed)
        v.addWidget(setting("OBS address", "The streaming PC. In OBS: Tools → WebSocket Server Settings → Enable, then Show Connect Info.", self.addr))
        self.pw = QLineEdit(self.cfg["password"])
        self.pw.setEchoMode(QLineEdit.Password)
        self.pw.editingFinished.connect(self._fields_changed)
        v.addWidget(setting("Password", "From Show Connect Info in OBS", self.pw))
        self.source_box = QComboBox()
        self.source_box.setEditable(True)
        self.source_box.setMinimumWidth(260)
        if self.cfg["source"]:
            self.source_box.addItem(self.cfg["source"])
        self.source_box.setCurrentText(self.cfg["source"])
        self.source_box.currentTextChanged.connect(self._source_changed)
        v.addWidget(setting("PTZ source in OBS", "The OBS source that shows this camera. The list fills in once OBS is connected.", self.source_box))
        self.state_label = label("", "muted", wrap=True)
        v.addWidget(setting("Status", "", self.state_label))
        v.addStretch(1)
        self._tab = w
        self._refresh_tab()
        return w

    def _set_enabled(self, on):
        self.cfg["enabled"] = bool(on)
        self.start()
        self.win._save()

    def _fields_changed(self):
        addr, pw = self.addr.text().strip(), self.pw.text()
        if (addr, pw) != (self.cfg["address"], self.cfg["password"]):
            self.cfg["address"], self.cfg["password"] = addr, pw
            self.start()
            self.win._save()

    def _source_changed(self, text):
        self.cfg["source"] = text.strip()
        if self.link:
            self.link.set_source(self.cfg["source"])

    def _refresh_tab(self):
        if self._tab is None:
            return
        self.state_label.setText(("● " if self.connected else "") + self.detail)
