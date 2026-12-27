"""Presets and key handling in the window: 20 slots, bank switching, Shift+digit store, names, the stage slot.

    QT_QPA_PLATFORM=offscreen .venv/bin/python -m tests.test_presets
"""
import os
import sys
import tempfile

os.environ["HOME"] = os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real config
for _k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):  # Linux reads these before HOME
    os.environ.pop(_k, None)
os.environ["PTZ_NO_UPDATE_CHECK"] = "1"

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtWidgets import QApplication, QMessageBox

from ptztracker import app as appmod
from ptztracker import keys
from ptztracker import ptz as ptzmod

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


class Cam(ptzmod.PTZBase):
    def __init__(self):
        self.log = []

    def recall_preset(self, n, speed=1.0):
        self.log.append(("recall", n))

    def store_preset(self, n):
        self.log.append(("store", n))

    def home(self):
        self.log.append(("home",))

    def one_push_af(self):
        self.log.append(("af",))

    def focus(self, s):
        self.log.append(("focus", s))

    def zoom(self, s):
        self.log.append(("zoom", s))


def main():
    app = QApplication.instance() or QApplication([])
    w = appmod.MainWindow()
    w.isActiveWindow = lambda: True
    w.cam = Cam()

    def key(k, press=True, shift=False):
        mods = Qt.ShiftModifier if shift else Qt.NoModifier
        e = QKeyEvent(QEvent.KeyPress if press else QEvent.KeyRelease, int(k), mods)
        return w.eventFilter(None, e)

    check("20 preset buttons in a 5 x 4 grid", len(w.preset_btns) == 20)
    key(Qt.Key_3)
    check("key 3 recalls preset 3", w.cam.log[-1] == ("recall", 3), w.cam.log)
    key(Qt.Key_0)
    check("key 0 recalls preset 10", w.cam.log[-1] == ("recall", 10))
    key(Qt.Key_At, shift=True)
    check("Shift+2 (arrives as @) stores preset 2", w.cam.log[-1] == ("store", 2), w.cam.log)

    w.binds.assign("bank", 0, keys.key_code("N"))  # bank has no key by default
    w._binds_changed()
    key(Qt.Key_N)
    check("the bank key switches to bank 2 and the hint says 11-20", w.bank == 1 and "11–20" in w.bank_hint.text(), w.bank_hint.text())
    key(Qt.Key_3)
    check("bank 2: key 3 recalls preset 13", w.cam.log[-1] == ("recall", 13))
    key(Qt.Key_0)
    check("bank 2: key 0 recalls preset 20", w.cam.log[-1] == ("recall", 20))
    key(Qt.Key_Exclam, shift=True)
    check("bank 2: Shift+1 stores preset 11", w.cam.log[-1] == ("store", 11))
    check("both banks look clickable (only the keys follow the bank)", w.preset_btns[12].styleSheet() == w.preset_btns[2].styleSheet() == "")
    saved = w.pan_speed, w._zoom_scale
    w.pan_speed, w._zoom_scale, w.held = 0.01, (lambda: 1.0), {"mouse": (0.25, -0.5)}
    check("a video drag's speed is its length, not the speed slider", w._manual_target() == (0.25, -0.5), w._manual_target())
    (w.pan_speed, w._zoom_scale), w.held = saved, {}
    key(Qt.Key_N)
    check("pressing it again goes back to bank 1", w.bank == 0 and "1–10" in w.bank_hint.text())

    # names
    w._set_preset_name(3, "Pulpit")
    check("name shows under the number", w.preset_btns[2].text() == "3\nPulpit" and w.cfg["preset_names"] == {"3": "Pulpit"}, w.preset_btns[2].text())
    w._set_preset_name(3, "  ")
    check("empty name clears it", w.preset_btns[2].text() == "3" and "3" not in w.cfg["preset_names"])

    # stage slot
    w.stage.home_preset = 10
    w._refresh_presets()
    check("the stage slot is labelled Stage", w.preset_btns[9].text() == "10\nStage")
    asked = []
    QMessageBox.question = staticmethod(lambda *a, **k: (asked.append(a[1]), QMessageBox.No)[1])
    n = len(w.cam.log)
    key(Qt.Key_ParenRight, shift=True)
    check("storing into the stage slot asks first, and No keeps it", asked and len(w.cam.log) == n, asked)
    QMessageBox.question = staticmethod(lambda *a, **k: QMessageBox.Yes)
    key(Qt.Key_ParenRight, shift=True)
    check("Yes stores it", w.cam.log[-1] == ("store", 10))

    # other keys come from the binds
    key(Qt.Key_H)
    check("H still acts", ("home",) in w.cam.log)
    key(Qt.Key_E)
    key(Qt.Key_E, press=False)
    check("E zooms in and releasing stops", w.cam.log[-2][0] == "zoom" and w.cam.log[-2][1] > 0 and w.cam.log[-1] == ("zoom", 0), w.cam.log[-2:])
    key(Qt.Key_BracketLeft)
    check("[ focuses near", w.cam.log[-1] == ("focus", -0.5))
    w.binds.assign("focus_once", 0, keys.key_code("J"))
    w._binds_changed()
    n = len(w.cam.log)
    key(Qt.Key_J)
    check("a key bound to focus once works", w.cam.log[n:] == [("af",)], w.cam.log[n:])
    from PySide6.QtWidgets import QPushButton

    once = [b for b in w.rail.findChildren(QPushButton) if b.text().startswith("Once")]
    check("button labels follow the binds", once and once[0].text().endswith("J"), [b.text() for b in once])
    step, zoom = w.pt_step, w.zoom_speed
    key(Qt.Key_V)
    check("V lowers the pan/tilt step, not zoom", w.pt_step == step - 1 and w.zoom_speed == zoom)
    key(Qt.Key_B)
    key(Qt.Key_B)
    check("B raises it", w.pt_step == step + 1)
    key(Qt.Key_F)
    check("F lowers zoom speed by 5 %, not pan/tilt", abs(w.zoom_speed - (zoom - 0.05)) < 1e-9 and w.pt_step == step + 1)
    key(Qt.Key_G)
    key(Qt.Key_G)
    check("G raises it", abs(w.zoom_speed - (zoom + 0.05)) < 1e-9 and w.view._toast[0] == f"Zoom speed {round((zoom + 0.05) * 100)} %", w.view._toast)
    w._target_stat({})
    no_target = w.release_btn.isEnabled()
    w.worker.tracking_enabled = True
    w._target_stat({"box": (0, 0, 10, 10)})
    check("the release ✕ works only while someone is locked", not no_target and w.release_btn.isEnabled())
    w.worker.tracking_enabled = False
    w._target_stat({})
    check("unbound key is left alone", key(Qt.Key_J, press=False) is False and key(Qt.Key_K) is False)
    w.cam.log.clear()
    w.eventFilter(None, QKeyEvent(QEvent.KeyPress, int(Qt.Key_Comma), Qt.ControlModifier))
    check("Ctrl+, opens settings", w.settings_dialog.isVisible())

    # Canon API: names and recall speed come from the camera, unless set here
    class CanonCam(Cam):
        caps = frozenset({"preset_speed"})

        def recall_preset(self, n, speed=None, secs=None):
            self.log.append(("recall", n, speed) if secs is None else ("recall", n, "secs", secs))

        def store_preset(self, n, name=None, speed=None):
            self.log.append(("store", n, speed))
            self.names[n] = name

    w.cam = CanonCam()
    w.cam.names = {}
    w.canon_api = object()  # any client: _canon_update only checks that one is connected
    w.cfg["preset_names"].pop("4", None)
    w._canon_update({"p.4.name.utf8": "Lectern", "p.5.name.utf8": "Choir"})
    check("the camera's preset names show on the grid", "Lectern" in w.preset_btns[3].text() and w.preset_name(5) == "Choir", w.preset_btns[3].text())
    w.canon_kept.emit("me.gain", "40")
    check("a picture change the camera didn't take is said in plain words", w.view._toast[0] == "The camera kept Gain at 4 dB", w.view._toast)
    w._set_preset_name(5, "Band")
    check("a name given here wins over the camera's", w.preset_name(5) == "Band" and "Band" in w.preset_btns[4].text())
    w._set_preset_speed(4, 30)
    w.preset(4)
    w.preset(5)
    check("recall sends a preset's own speed, else the camera's saved one", w.cam.log[-2:] == [("recall", 4, 30), ("recall", 5, None)], w.cam.log[-2:])
    w.preset(4, store=True)
    check("storing keeps the preset's speed", w.cam.log[-1] == ("store", 4, 30), w.cam.log[-1])
    w.preset(5, store=True)
    check("storing sends the name given here to the camera", w.cam.names[5] == "Band" and w.cam.log[-1] == ("store", 5, None), (w.cam.names, w.cam.log[-1]))
    check("the speed shows in the tooltip", "Recall speed 30" in w.preset_btns[3].toolTip())
    w._set_preset_speed(4, None)
    w.preset(4)
    check("clearing it goes back to the camera's saved speed", w.cam.log[-1] == ("recall", 4, None) and "4" not in w.cfg["preset_speeds"])
    w.canon_info = {"p.ptzspeed.min": "1", "p.ptzspeed.max": "90"}
    w._refresh_presets()
    check("speed slider follows the camera's range, saved speed by default", w.pspeed.slider.maximum() == 90 and w.pmode.currentData() == "saved" and w.pspeed.isHidden())

    def pick(mode):
        w.pmode.setCurrentIndex(w.pmode.findData(mode))
        w.pmode.activated.emit(w.pmode.currentIndex())

    pick("speed")
    w.pspeed.slider.setValue(55)
    w.preset(7)
    w.preset(4)
    check("default speed applies to presets without their own", w.cam.log[-2:] == [("recall", 7, 55), ("recall", 4, 55)] and w.cfg["preset_speed_default"] == 55, w.cam.log[-2:])
    w._set_preset_speed(4, 30)
    w.preset(4)
    check("a preset's own speed beats the default", w.cam.log[-1] == ("recall", 4, 30))
    pick("time")
    w.ptime.slider.setValue(8)
    w.preset(7)
    w.preset(4)
    check("time mode: presets arrive in the set seconds; a preset's own speed still wins",
          w.cam.log[-2:] == [("recall", 7, "secs", 8), ("recall", 4, 30)] and w.cfg["preset_recall_secs"] == 8 and w.cfg["preset_speed_default"] is None, w.cam.log[-2:])
    w._refresh_presets()
    check("time mode shows again after a refresh", w.pmode.currentData() == "time" and not w.ptime.isHidden() and w.pspeed.isHidden())
    w._set_preset_speed(4, None)
    pick("saved")
    check("Camera's saved speed clears the default speed and time", w.cfg["preset_speed_default"] is None and w.cfg["preset_recall_secs"] is None)
    w.cam = Cam()
    w._set_preset_speed(6, 50)
    w.preset(6)
    check("NDI / VISCA recall ignores Canon preset speeds", w.cam.log[-1] == ("recall", 6), w.cam.log[-1])
    from PySide6.QtCore import QPoint, QPointF
    from PySide6.QtGui import QWheelEvent

    w.show()
    w.pspeed.slider.setValue(40)
    wheel = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.ScrollPhase.NoScrollPhase, False)
    check("the wheel is eaten over a slider", w.eventFilter(w.pspeed.slider, wheel) is True and w.pspeed.slider.value() == 40)
    # preset pictures: storing takes one from the video; the tile paints it; clearing removes it
    import numpy as np
    from ptztracker import thumbs
    w.cam = Cam()
    w.store_mode = False
    w._last_frame = np.full((1080, 1920, 3), 90, np.uint8)
    w.preset(7, store=True)
    check("storing a preset saves its picture", thumbs.has_thumb(7) and w.preset_btns[6].has_picture())
    w.preset_btns[6].grab()  # paints the picture tile without error
    w._clear_picture(7)
    check("clearing a picture removes it", not thumbs.has_thumb(7) and not w.preset_btns[6].has_picture())
    w._last_frame = None
    w._take_picture(8)
    check("no video, no picture", not thumbs.has_thumb(8))
    w._last_frame = np.full((1080, 1920, 3), 90, np.uint8)
    w._recalled = 9
    w.poller = None
    w._picture_after_recall(9)
    check("a recall with no picture fills it once the camera is there", thumbs.has_thumb(9))
    w._recalled = 3
    w._picture_after_recall(11)
    check("no picture if the camera has moved on", not thumbs.has_thumb(11))

    w.worker.stop()
    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
