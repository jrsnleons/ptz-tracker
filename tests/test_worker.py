"""Worker behaviour with a fake video source and camera (no hardware needed).

    .venv/bin/python -m tests.test_worker
"""
import os
import sys
import tempfile
import time

os.environ["HOME"] = os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real config
for _k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):  # Linux reads these before HOME
    os.environ.pop(_k, None)

import numpy as np
from PySide6.QtCore import QCoreApplication

from ptztracker import ptz as ptzmod
from ptztracker.worker import TrackerWorker
from ptztracker.sources import LatestFrame
from ptztracker.stage import StageSettings
from ptztracker.tracking import TrackSettings


class FakeDetector:
    provider = "fake"

    def __init__(self):
        self.x = 1400  # head right of centre, so tracking pans

    def detect(self, frame):
        return np.array([[self.x, 300, self.x + 80, 400, 0.9]], dtype=np.float32)


class FakeSource:
    name = "fake"

    def __init__(self):
        self.latest = LatestFrame()
        self.frame = np.zeros((1080, 1920, 3), np.uint8)
        self.live = True

    def feed(self):
        if self.live:
            self.latest.put(self.frame)

    def read(self, timeout=0.05):
        return self.latest.get(timeout)


class FakeCam(ptzmod.PTZBase):
    def __init__(self):
        self.pt = (0.0, 0.0)
        self.stops = 0
        self.recalls = 0

    def pan_tilt(self, pan, tilt):
        self.pt = (pan, tilt)

    def stop(self):
        self.stops += 1
        self.pt = (0.0, 0.0)

    def recall_preset(self, n, speed=1.0):
        self.recalls += 1


def pump(app, src, seconds, fps=30):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        src.feed()
        app.processEvents()
        time.sleep(1 / fps)


def main():
    app = QCoreApplication(sys.argv)
    w = TrackerWorker(FakeDetector(), TrackSettings(), StageSettings())
    src, cam = FakeSource(), FakeCam()
    events, frames = [], []
    w.stage_event.connect(events.append)
    w.frame_ready.connect(lambda d: frames.append(d))  # never clears gui_busy: a GUI that is stuck painting
    w.set_io(src, cam, None)
    w.tracking_enabled = True
    w.start()
    ok = True

    pump(app, src, 1.0)
    moving = cam.pt[0] > 0
    print(("PASS" if moving else "FAIL") + f"  tracking pans toward the head (pan {cam.pt[0]:+.2f})")
    ok &= moving

    stuck = len(frames) == 1
    print(("PASS" if stuck else "FAIL") + f"  stuck GUI gets 1 frame, not a backlog ({len(frames)} queued)")
    ok &= stuck

    src.live = False
    stops = cam.stops
    pump(app, src, 1.0)
    stopped = cam.stops > stops and cam.pt == (0.0, 0.0)
    print(("PASS" if stopped else "FAIL") + f"  video stall stops the camera ({events[-1] if events else 'no event'})")
    ok &= stopped

    # homing must finish even with no video arriving
    w.request_home()
    w._home_request = False
    w.go_home(cam, "test")
    pump(app, src, 1.5)
    homed = w.homing is None and cam.recalls == 1
    print(("PASS" if homed else "FAIL") + f"  homing completes with no video (recalls {cam.recalls}, state {w.stage_state})")
    ok &= homed

    # resume zoom: ease toward the set zoom level, capped at the resume speed, then stop
    class P:
        hfov = 45.0

        def latest(self, max_age=1.0):
            return self

    w.poller, w.manual_active = P(), False
    w.stage.resume_speed, w._resume_fov = 0.3, 30.0
    z_in = w._resume_zoom()
    w.poller.hfov = 30.4
    z_done = w._resume_zoom()
    zoom_ok = z_in == 0.3 and z_done is None and w._resume_fov is None
    print(("PASS" if zoom_ok else "FAIL") + f"  resume zoom eases in at the capped speed ({z_in}) and stops when there ({z_done})")
    ok &= zoom_ok

    # idle detection: tracking off -> a few detections a second, not one per frame
    w.tracking_enabled, w.homing = False, None
    w._last_det_t, w._last_det_shape = 100.0, (1080, 1920, 3)
    shp = (1080, 1920, 3)
    idle_skip = not w._needs_detect(100.05, None, shp)
    idle_due = w._needs_detect(100.0 + 0.25, None, shp)
    click_now = w._needs_detect(100.05, (10, 10), shp)
    w.tracking_enabled = True
    track_now = w._needs_detect(100.05, None, shp)
    w.tracking_enabled = False
    rate_ok = idle_skip and idle_due and click_now and track_now
    print(("PASS" if rate_ok else "FAIL") + "  idle detection is throttled; tracking and clicks always detect")
    ok &= rate_ok

    w.stop()
    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
