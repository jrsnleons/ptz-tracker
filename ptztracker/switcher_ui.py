"""Settings → Switcher: the GoStream tally (which input is on program) and the OBS link (stream start for chapters,
and the scenes the phone remote can switch).

Both links run on their own threads; their state is relayed onto the Qt thread with signals."""
import html

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QFrame, QLineEdit, QScrollArea, QSpinBox, QVBoxLayout, QWidget

from . import gostream, obs_link


class SwitcherLinks(QObject):
    gs_program = Signal(object)  # 0-based program input, or None
    gs_status = Signal(bool, str)
    obs_status = Signal(bool, str)
    obs_scenes = Signal()  # the scene list or the live scene changed
    scene_failed = Signal(str, str)  # remote device id, why its scene switch failed

    def __init__(self, win):
        super().__init__(win)
        self.win = win
        cfg = win.cfg
        cfg.setdefault("gostream_tally", True)
        o = cfg.get("obs")
        if not isinstance(o, dict):
            o = {}
        o.pop("source", None)  # 1.6 previews read OBS's program; the tally is the GoStream's now
        for k, v in obs_link.DEFAULTS.items():
            o.setdefault(k, v)
        cfg["obs"] = self.obs_cfg = o
        self.cfg = cfg
        self.tally = None  # gostream.TallyListener
        self.program = None  # 0-based input on program, while the switcher reports it
        self.gs_connected, self.gs_detail = False, "Off"
        self.link = None  # obs_link.OBSLink; the chapters read its stream_start
        self.obs_connected, self.obs_detail = False, "Off"
        self.gs_program.connect(self._on_program)
        self.gs_status.connect(self._on_gs_status)
        self.obs_status.connect(self._on_obs_status)
        self.obs_scenes.connect(self._push_remote)
        self.scene_failed.connect(lambda cid, text: self.win.remote.toast(cid, text))
        self._tab = None

    # ---------------- lifecycle
    def start(self):
        self.start_tally()
        self.start_obs()

    def shutdown(self):
        self._stop_tally()
        self._stop_obs()

    def start_tally(self):
        self._stop_tally()
        ip = self.cfg.get("gostream_ip", "").strip()
        if self.cfg["gostream_tally"] and ip:
            self.gs_detail = "Connecting…"
            self.tally = gostream.TallyListener(ip, self.gs_program.emit, self.gs_status.emit)
            self.tally.start()
        else:
            self.gs_detail = "Off" if not self.cfg["gostream_tally"] else "No GoStream address set"
        self._refresh_tab()

    def _stop_tally(self):
        if self.tally:
            self.tally.stop()
        self.tally = None
        self.gs_connected = False
        self._on_program(None)

    def start_obs(self):
        self._stop_obs()
        o = self.obs_cfg
        if o["enabled"] and o["address"].strip():
            self.obs_detail = "Connecting…"
            self.link = obs_link.OBSLink(o["address"], o["password"], self.obs_status.emit, self.obs_scenes.emit)
            self.link.start()
        else:
            self.obs_detail = "Off" if not o["enabled"] else "No OBS address set"
        self._refresh_tab()
        self._push_remote()

    def _stop_obs(self):
        if self.link:
            self.link.stop()
        self.link = None
        self.obs_connected = False

    # ---------------- state
    def ptz_on_program(self):
        """True / False when the switcher has said what is on program, else None (unknown)."""
        if self.program is None:
            return None
        return self.program == int(self.cfg["director"]["ptz_input"]) - 1

    def status_dict(self):
        """For the preflight check."""
        return {"enabled": bool(self.cfg["gostream_tally"]), "connected": self.gs_connected and self.program is not None,
                "detail": self.gs_detail}

    def _on_program(self, p):
        if p != self.program:
            self.program = p
            self.win._update_tally()
            self._refresh_tab()

    def _on_gs_status(self, connected, detail):
        self.gs_connected, self.gs_detail = connected, detail
        self._refresh_tab()

    def _on_obs_status(self, connected, detail):
        self.obs_connected, self.obs_detail = connected, detail
        self._refresh_tab()
        self._push_remote()

    # ---------------- OBS scenes for the phone remote
    def _push_remote(self):
        self.win.remote.push_state()

    def obs_state(self):
        """The remote state's "obs" part. Read from the link itself, so a late signal from an old one can't mislead."""
        if not self.obs_cfg["phone_scenes"]:
            return {"allowed": False}
        link = self.link
        if link is None:
            detail = "No OBS address set on the PC" if self.obs_cfg["enabled"] else "The OBS connection is off on the PC"
            return {"allowed": True, "connected": False, "detail": detail, "scenes": [], "scene": None}
        return {"allowed": True, "connected": link.connected, "detail": link.detail, "scenes": link.scenes,
                "scene": link.scene if link.connected else None}

    def switch_scene(self, name, cid):
        """A phone (cid) asked for a scene. It hears back only when it didn't work: the live mark comes from OBS."""
        if not self.obs_cfg["phone_scenes"]:
            self.scene_failed.emit(cid, "Switching OBS scenes from a phone is turned off on the PC")
        elif self.link is None:
            self.scene_failed.emit(cid, self.obs_state()["detail"])
        else:
            self.link.switch_scene(name, lambda ok, error: None if ok else self.scene_failed.emit(cid, error))

    # ---------------- settings tab
    def tab(self):
        from .widgets import Switch, label, setting

        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(4, 16, 4, 4)
        v.setSpacing(16)
        v.addWidget(label("GoStream switcher", "section"))
        self.tally_switch = Switch("Show the switcher's program as the tally on the video")
        self.tally_switch.setChecked(self.cfg["gostream_tally"])
        self.tally_switch.toggled.connect(self._tally_toggled)
        v.addWidget(setting("On-air tally", "A red ON AIR ring on the video when the PTZ's input is on program, even after a cut by hand. It only reads the switcher.", self.tally_switch))
        self.gs_ip = QLineEdit(self.cfg.get("gostream_ip", ""))
        self.gs_ip.setPlaceholderText("192.168.254.123")
        self.gs_ip.setFixedWidth(240)
        self.gs_ip.editingFinished.connect(self._gs_ip_changed)
        v.addWidget(setting("Switcher address", "Also used by the AUTO key and the auto director", self.gs_ip))
        self.ptz_in = QSpinBox()
        self.ptz_in.setRange(1, 8)
        self.ptz_in.setValue(int(self.cfg["director"]["ptz_input"]))
        self.ptz_in.setFixedWidth(120)
        self.ptz_in.valueChanged.connect(self._ptz_input_changed)
        v.addWidget(setting("PTZ input", "The switcher input this camera is on, as in the planner's Setup", self.ptz_in))
        self.gs_label = label("", "muted", wrap=True)
        v.addWidget(setting("Status", "Without an answer from the switcher, the ring shows the auto director's guess", self.gs_label))

        v.addSpacing(8)
        v.addWidget(label("OBS", "section"))
        self.obs_switch = Switch("Connect to OBS")
        self.obs_switch.setChecked(self.obs_cfg["enabled"])
        self.obs_switch.toggled.connect(self._obs_toggled)
        v.addWidget(setting("OBS connection", "Chapters count from the moment OBS went live. It changes nothing in OBS unless phones may switch scenes, below.", self.obs_switch))
        self.obs_addr = QLineEdit(self.obs_cfg["address"])
        self.obs_addr.setPlaceholderText("192.168.254.50:4455")
        self.obs_addr.setFixedWidth(240)
        self.obs_addr.editingFinished.connect(self._obs_fields)
        v.addWidget(setting("OBS address", "The streaming PC. In OBS: Tools → WebSocket Server Settings → Enable, then Show Connect Info.", self.obs_addr))
        self.obs_pw = QLineEdit(self.obs_cfg["password"])
        self.obs_pw.setEchoMode(QLineEdit.Password)
        self.obs_pw.setFixedWidth(240)
        self.obs_pw.editingFinished.connect(self._obs_fields)
        v.addWidget(setting("Password", "From Show Connect Info in OBS", self.obs_pw))
        self.scenes_switch = Switch("Let phones switch OBS scenes")
        self.scenes_switch.setChecked(self.obs_cfg["phone_scenes"])
        self.scenes_switch.toggled.connect(self._scenes_toggled)
        v.addWidget(setting("Scenes on the phone remote", "Adds a Scenes tab for every paired phone. A tap there changes the live scene straight away, even while this PC drives the camera.", self.scenes_switch))
        self.obs_label = label("", "muted", wrap=True)
        v.addWidget(setting("Status", "Retries by itself if OBS restarts", self.obs_label))
        v.addStretch(1)
        self._tab = w
        self._refresh_tab()
        scroll = QScrollArea()
        scroll.setWidget(w)
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        return scroll

    def _tally_toggled(self, on):
        self.cfg["gostream_tally"] = bool(on)
        self.start_tally()
        self.win._save()

    def _gs_ip_changed(self):
        ip = self.gs_ip.text().strip()
        if ip != self.cfg.get("gostream_ip", ""):
            self.cfg["gostream_ip"] = ip
            self.start_tally()
            self.win._save()

    def _ptz_input_changed(self, n):
        self.cfg["director"]["ptz_input"] = int(n)
        if self.win.director:
            self.win.director.ptz_input = int(n)
        self.win._update_tally()

    def _obs_toggled(self, on):
        self.obs_cfg["enabled"] = bool(on)
        self.start_obs()
        self.win._save()

    def _scenes_toggled(self, on):
        self.obs_cfg["phone_scenes"] = bool(on)
        if on and not self.obs_cfg["enabled"]:
            self.obs_switch.setChecked(True)  # scenes need the connection
        self._push_remote()
        self.win._save()

    def _obs_fields(self):
        addr, pw = self.obs_addr.text().strip(), self.obs_pw.text()
        if (addr, pw) != (self.obs_cfg["address"], self.obs_cfg["password"]):
            self.obs_cfg["address"], self.obs_cfg["password"] = addr, pw
            self.start_obs()
            self.win._save()

    def _refresh_tab(self):
        if self._tab is None:
            return
        from .widgets import DIM, OK

        def line(connected, detail):  # the green dot is the app's "connected" mark
            return f'<span style="color:{OK if connected else DIM}">●</span>&nbsp; {html.escape(detail)}'

        self.gs_label.setText(line(self.gs_connected and self.program is not None, self.gs_detail))
        self.obs_label.setText(line(self.obs_connected, self.obs_detail))
