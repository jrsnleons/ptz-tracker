"""Renders the main window, Settings, Planner and Monitor offscreen with a fake frame, for UI review.

    QT_QPA_PLATFORM=offscreen python -m tools.ui_shots out_dir
"""
import os
import sys
import tempfile
import time

os.environ["HOME"] = os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real config
for _k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):  # Linux reads these before HOME
    os.environ.pop(_k, None)
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("PTZ_NO_UPDATE_CHECK", "1")

import numpy as np
from PySide6.QtWidgets import QApplication

from ptztracker.app import MainWindow
from ptztracker.widgets import STYLE, dark_palette


def frame():
    h, w = 720, 1280
    y = np.linspace(40, 90, h, dtype=np.uint8)[:, None]
    f = np.dstack([np.repeat(y, w, 1)] * 3).copy()
    f[300:720, 560:720] = (70, 60, 55)  # a "person"
    f[200:300, 590:690] = (120, 150, 190)  # head
    return f


def main(out):
    os.makedirs(out, exist_ok=True)
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setStyleSheet(STYLE)
    w = MainWindow()
    w.resize(1440, 900)
    w.show()

    class Src:
        name = "CR-N300"

        def close(self):
            pass

    w.source = Src()
    w._set_connected(True)
    data = {"frame": frame(), "dets": [(590, 200, 690, 300), (200, 260, 270, 330)], "box": (590, 200, 690, 300), "lost": False,
            "ignored": 0, "fps": 30.0, "timing": (12, 0, 0), "pos": None, "bounds": None}
    w.set_tracking(True)
    w._light_preset(2)
    w._set_preset_name(1, "Pulpit")
    w._set_preset_name(2, "Wide")
    w._set_preset_name(3, "Choir")
    for _ in range(3):
        w._show_frame(data)
        app.processEvents()
        time.sleep(0.25)
    w.view.toast("Preset 2 recalled")
    time.sleep(0.3)
    w._show_frame(data)
    app.processEvents()
    w.grab().save(os.path.join(out, "main.png"))
    # motion states: stacked toasts, the track button looking for a head, the homing banner with its progress
    w.view.toast("Pan / tilt speed 9")
    w.view.toast("Preset keys 11–20")
    time.sleep(0.3)
    w._show_frame(dict(data, box=None, stage_state="homing", home_progress=0.6))
    app.processEvents()
    w.grab().save(os.path.join(out, "motion.png"))
    w.set_tracking(False)
    time.sleep(0.3)
    w._show_frame(data)
    app.processEvents()
    w.grab().save(os.path.join(out, "main_off.png"))
    w.settings_dialog.resize(820, 640)
    tabs = {w.tabs.tabText(i): i for i in range(w.tabs.count())}
    for tab, name in (("Camera", "settings_camera"), ("Switcher", "settings_switcher"), ("About", "settings_about")):
        w.open_settings(tabs[tab])
        app.processEvents()
        w.settings_dialog.grab().save(os.path.join(out, f"{name}.png"))
    w.settings_dialog.hide()

    # Check (preflight) with a mix of results, and Chapters with a service's marks
    from ptztracker import preflight as pf
    from ptztracker.preflight_ui import PreflightDialog

    dlg = PreflightDialog(w)
    dlg.show_results([
        pf.Check("Camera connection", pf.OK, "CR-N300"), pf.Check("Video", pf.OK, "30 fps"),
        pf.Check("Camera IP", pf.OK, "192.168.254.122 answers, position readout live"),
        pf.Check("Head detection", pf.WARN, "Running on the CPU: slower, and competes with the stream"),
        pf.Check("Stage shot", pf.OK, "Preset 10"), pf.Check("ProPresenter", pf.FAIL, "192.168.254.50:50001 does not answer"),
        pf.Check("GoStream", pf.OK, "192.168.254.123"), pf.Check("On-air tally", pf.OK, "Program: input 2"),
        pf.Check("Phone remote", pf.SKIP, "Off"),
    ])
    dlg.show()
    app.processEvents()
    dlg.grab().save(os.path.join(out, "preflight.png"))
    dlg.close()
    ch = w.chapters
    t0 = time.time() - 3000
    ch.ch.begin(t0)
    for dt, title in ((40, "Welcome"), (300, "Way Maker"), (620, "Goodness of God"), (1500, "Sermon"), (2900, "Response")):
        ch.ch.mark(title, t0 + dt)
    ch.open()
    app.processEvents()
    ch.window.grab().save(os.path.join(out, "chapters.png"))
    ch.window.close()
    w.open_planner()
    app.processEvents()
    if w.planner:
        w.planner.grab().save(os.path.join(out, "planner.png"))
    os._exit(0)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "shots")
