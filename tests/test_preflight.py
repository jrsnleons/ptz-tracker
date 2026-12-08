"""Preflight checks with fake probes (no network).

    .venv/bin/python -m tests.test_preflight
"""
import os
import sys
import tempfile

os.environ["HOME"] = os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real config
for _k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):
    os.environ.pop(_k, None)
os.environ["PTZ_NO_UPDATE_CHECK"] = "1"

from ptztracker import preflight as pf

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


def by(checks):
    return {c.name: c for c in checks}


GOOD = {
    "connected": True, "source_name": "PTZ", "fps": 30.0, "frame_age": 0.1, "camera_ip": "10.0.0.2",
    "position_fresh": True, "detector": "DmlExecutionProvider", "gpu_expected": True, "stage_saved": True,
    "stage_enabled": True, "stage_preset": 10, "propresenter": "10.0.0.5:50001", "gostream_ip": "10.0.0.6",
    "director_used": True, "gs_tally": {"enabled": True, "connected": True, "detail": "Program: input 3"},
    "remote_enabled": False,
}


def main():
    up = lambda h, p: True
    down = lambda h, p: False
    r = pf.run_checks(GOOD, tcp=up, pp_version=lambda a: "ProPresenter 7.9")
    check("a ready booth is all green", pf.worst(r) == pf.OK, [(c.name, c.level) for c in r if c.level != pf.OK])

    r = by(pf.run_checks({**GOOD, "connected": False}, tcp=up, pp_version=lambda a: "x"))
    check("not connected is red, video skipped", r["Camera connection"].level == pf.FAIL and r["Video"].level == pf.SKIP)

    r = by(pf.run_checks({**GOOD, "fps": 9.0}, tcp=up, pp_version=lambda a: "x"))
    check("low fps is amber", r["Video"].level == pf.WARN)
    r = by(pf.run_checks({**GOOD, "frame_age": 5.0}, tcp=up, pp_version=lambda a: "x"))
    check("frozen video is red", r["Video"].level == pf.FAIL)

    r = by(pf.run_checks({**GOOD, "position_fresh": False}, tcp=down, pp_version=lambda a: None))
    check("dead camera IP, ProPresenter and GoStream are red",
          r["Camera IP"].level == pf.FAIL and r["ProPresenter"].level == pf.FAIL and r["GoStream"].level == pf.FAIL)
    r = by(pf.run_checks({**GOOD, "position_fresh": False}, tcp=up, pp_version=lambda a: None))
    check("ProPresenter port open but no API is amber", r["ProPresenter"].level == pf.WARN and r["Camera IP"].level == pf.WARN)

    r = by(pf.run_checks({**GOOD, "detector": "CPUExecutionProvider"}, tcp=up, pp_version=lambda a: "x"))
    check("CPU detection on Windows/Mac is amber", r["Head detection"].level == pf.WARN)
    r = by(pf.run_checks({**GOOD, "detector": "CPUExecutionProvider", "gpu_expected": False}, tcp=up, pp_version=lambda a: "x"))
    check("CPU detection on Linux is fine", r["Head detection"].level == pf.OK)

    r = by(pf.run_checks({**GOOD, "stage_saved": False, "propresenter": "", "gs_tally": {"enabled": False}}, tcp=up))
    check("no stage amber, no ProPresenter / tally skipped",
          r["Stage shot"].level == pf.WARN and r["ProPresenter"].level == pf.SKIP and r["On-air tally"].level == pf.SKIP)
    r = by(pf.run_checks({**GOOD, "gs_tally": {"enabled": True, "connected": False, "detail": "Connected, but the switcher reports no program input"}}, tcp=up, pp_version=lambda a: "x"))
    check("tally on but no program reported is amber, and says the ring guesses", r["On-air tally"].level == pf.WARN and "guess" in r["On-air tally"].detail)

    check("address parsing", pf.split_addr("http://1.2.3.4:50001/v1", 1) == ("1.2.3.4", 50001) and pf.split_addr("host", 7) == ("host", 7))

    # the window builds a snapshot without error, and the dialog fills in
    from PySide6.QtWidgets import QApplication
    from ptztracker import app as appmod
    from ptztracker.preflight_ui import PreflightDialog

    app = QApplication.instance() or QApplication([])
    w = appmod.MainWindow()
    snap = w._preflight_snapshot()
    check("window snapshot has every field", set(GOOD) <= set(snap), set(GOOD) - set(snap))
    dlg = PreflightDialog(w)
    dlg.show_results(pf.run_checks(snap, tcp=down))
    check("dialog shows a red summary when not connected", "Not ready" in dlg.summary.text(), dlg.summary.text())
    w.worker.stop()

    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
