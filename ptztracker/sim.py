"""Director simulator: rehearse the auto director at home with a ProPresenter snapshot and a stream recording.

    python -m ptztracker.sim sim/2026-11-29 --media stream.mp4

- Serves the snapshot (ptztracker/pp_snapshot.py) as a fake ProPresenter on 127.0.0.1:<port>, so the app's Director
  planner can load the songs and make plans with no church network.
- You play the operator: click a slide (or → / Space, ← back) while the recording plays.
- The real director code decides shots from the plans in config.json (re-read on every slide, so planner edits apply
  at once) and from the recording's audio. A fake camera and switcher only log what would happen: nothing here talks
  to the camera or the GoStream.
"""
import argparse
import json
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

from . import director
from .config import load_config

RATE = 16000  # audio for the backup cues, as the app records it


# ---------------------------------------------------------------- fake ProPresenter

class Snapshot:
    def __init__(self, folder):
        self.dir = Path(folder)
        read = lambda p: json.loads((self.dir / p).read_text(encoding="utf-8"))  # noqa: E731
        self.version = read("version.json")
        self.active = read("playlist_active.json")
        self.playlist = read("playlist.json")
        self.presentations = {p.stem: read(f"presentations/{p.name}") for p in (self.dir / "presentations").glob("*.json")}

    def thumb(self, uuid, i):
        p = self.dir / "thumbs" / uuid / f"{i}.jpg"
        return p.read_bytes() if p.exists() else None

    def name(self, uuid):
        d = self.presentations.get(uuid, {})
        return (d.get("presentation", d).get("id") or {}).get("name", "")


def slide_origins(raw, arrangement=""):
    """Slide index in the arrangement -> index in group order (what ProPresenter's thumbnails are numbered by)."""
    p = raw.get("presentation", raw)
    groups, start, i = p.get("groups", []), {}, 0
    for g in groups:
        start[g.get("uuid")] = i
        i += len(g.get("slides", []))
    size = {g.get("uuid"): len(g.get("slides", [])) for g in groups}
    arr = next((a for a in p.get("arrangements", []) if arrangement and arrangement in (a["id"].get("uuid"), a["id"].get("name"))), None)
    order = [g for g in arr["groups"] if g in start] if arr else [g.get("uuid") for g in groups]
    return [start[g] + k for g in order for k in range(size[g])]


class FakeProPresenter:
    """The endpoints PTZ Tracker uses, answered from a snapshot. set_live() is the operator's click."""

    def __init__(self, snap, port=0):
        self.snap, self.lock = snap, threading.Lock()
        self.live = None  # (uuid, arrangement uuid, slide index)
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                body, kind = fake.answer(self.path.split("?")[0])
                self.send_response(200 if body is not None else 404)
                self.send_header("Content-Type", kind)
                self.end_headers()
                if body is not None:
                    self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
        self.port = self.server.server_port
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def set_live(self, uuid, arrangement, index):
        with self.lock:
            self.live = (uuid, arrangement, index)

    def answer(self, path):
        s, parts = self.snap, path.strip("/").split("/")
        with self.lock:
            live = self.live
        pl = (s.active.get("presentation") or {}).get("playlist") or {}
        if path == "/version":
            d = s.version
        elif path == "/v1/libraries":
            d = [{"uuid": "SIM", "name": "Snapshot", "index": 0}]
        elif path == "/v1/library/SIM":
            d = {"update_type": "all", "items": [{"uuid": u, "name": s.name(u), "index": i} for i, u in enumerate(s.presentations)]}
        elif path == "/v1/playlists":
            d = [{"id": pl, "field_type": "playlist", "children": []}]
        elif path == "/v1/playlist/active":
            item = {"presentation_info": {"presentation_uuid": live[0], "arrangement_uuid": live[1]}} if live else None
            d = {"presentation": {"playlist": pl, "playlist_item": item}, "announcements": {"playlist": None}}
        elif parts[:2] == ["v1", "playlist"] and len(parts) == 3:
            d = s.playlist if parts[2] == pl.get("uuid") else None
        elif path == "/v1/presentation/slide_index":
            pid = {"uuid": live[0], "name": s.name(live[0]), "index": 0} if live else None
            d = {"presentation_index": {"index": live[2], "presentation_id": pid} if live else None}
        elif parts[:2] == ["v1", "presentation"] and len(parts) == 5 and parts[3] == "thumbnail":
            img = s.thumb(parts[2], parts[4])
            return img, "image/jpeg"
        elif parts[:2] == ["v1", "presentation"] and len(parts) == 3:
            d = s.presentations.get(parts[2])
        else:
            d = None
        return (None if d is None else json.dumps(d).encode()), "application/json"

    def close(self):
        self.server.shutdown()


# ---------------------------------------------------------------- simulated director

class Engine:
    """The real Director with a pretend camera and switcher. `now` is the recording's clock (seconds)."""

    RECALL_SECS = 2.0  # off-air preset move of the pretend camera

    def __init__(self, load_cfg=None):
        self.load_cfg, self.lines = load_cfg or (lambda: load_config()), []
        self.reset()

    def reset(self):
        self.cfg = self.load_cfg()
        d = self.cfg["director"]
        self.d = director.Director(d["wide_input"], d["ptz_input"], d["shots"])
        self.moving_until, self.moving_to = 0.0, None

    def name(self, shot):
        return director.shot_name(shot, lambda n: self.cfg.get("preset_names", {}).get(str(n), ""))

    def log(self, now, text):
        self.lines.append(f"{int(now // 3600)}:{int(now % 3600 // 60):02d}:{now % 60:04.1f}  {text}")

    def slide(self, key, title, parts, index, prev, now):
        self.cfg = self.load_cfg()  # plans made in the planner apply at once
        self.d.defaults = dict(director.DEFAULT_SHOTS, **self.cfg["director"]["shots"])
        shot = director.slide_cue(self.d, self.cfg["director_plans"], key, parts, index, prev, now)
        flat = director.flatten(parts)
        group = flat[index][1] if 0 <= index < len(flat) else "?"
        self.log(now, f"{title}: slide {index + 1} ({group or 'no group'})" + (f"  → cue {self.name(shot)}" if shot is not None else ""))

    def audio_cue(self, kind, now):
        self.log(now, f"audio: {kind}")
        self.d.audio_cue(kind, now)

    def tick(self, now):
        for act, n in self.d.tick(now, now >= self.moving_until):
            if act == "cut":
                self.log(now, f"CUT → {'WIDE' if n == self.d.wide_input else self.name(self.d.on_air)}   (GoStream input {n})")
            elif act == "preset":
                self.moving_until, self.moving_to = now + self.RECALL_SECS, n
                self.log(now, f"PTZ moves to {self.name(n)} off air")
            elif act == "zoomout":
                self.moving_until = now + n
                self.log(now, f"PTZ zooms out slowly on air ({n} s)")
            else:
                secs = self.d.glide_secs or self.cfg["director"]["glide_secs"]
                self.moving_until, self.moving_to = now + secs, n
                self.log(now, f"PTZ glides on air to {self.name(n)} ({secs} s)")

    def on_air(self, now):
        a = self.d.on_air
        if a is None:
            return "(nothing switched yet)"
        if director.is_ptz(a) and now < self.moving_until:
            return f"{self.name(a)}  · gliding {self.moving_until - now:.0f} s"
        return self.name(a)

    def preview(self, now):
        if self.d.on_air == "wide" and now < self.moving_until:
            return f"PTZ moving to {self.name(self.moving_to)}"
        return ""


def decode_audio(media):
    """Mono 16 kHz int16 of the recording's sound (ffmpeg), or None."""
    try:
        out = subprocess.run(["ffmpeg", "-v", "error", "-i", str(media), "-vn", "-ac", "1", "-ar", str(RATE), "-f", "s16le", "-"],
                             capture_output=True, check=True).stdout  # fmt: skip
        return np.frombuffer(out, np.int16)
    except Exception as e:
        print(f"audio not decoded ({e}); audio cues off", file=sys.stderr)
        return None


# ---------------------------------------------------------------- window

def run(folder, media=None, port=49163):
    from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
    from PySide6.QtGui import QColor, QIcon, QKeySequence, QPixmap, QShortcut
    from PySide6.QtMultimedia import QAudioOutput, QMediaPlayer
    from PySide6.QtMultimediaWidgets import QVideoWidget
    from PySide6.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QListView, QListWidget, QListWidgetItem,
                                   QPushButton, QSlider, QSplitter, QVBoxLayout, QWidget)

    from .widgets import STYLE, dark_palette, label

    class SimWindow(QWidget):
        slide_seen = Signal(object)  # from the ProPresenter watch thread
        audio_ready = Signal(object)

        def __init__(self):
            super().__init__()
            self.setWindowTitle("Director simulator")
            self.resize(1500, 900)
            self.snap = Snapshot(folder)
            self.fake = FakeProPresenter(self.snap, port)
            self.pp = director.ProPresenter(f"127.0.0.1:{self.fake.port}")
            self.engine = Engine()
            self.song = None  # (uuid, arrangement, name, parts, thumbnail origins)
            self.audio, self.fed, self.cues, self.last_now = None, 0, director.AudioCues(RATE), 0.0
            self.t0 = time.monotonic()

            v = QVBoxLayout(self)
            v.addWidget(label(f"Fake ProPresenter at 127.0.0.1:{self.fake.port}: point the app's Director planner here "
                              "to plan these songs. Click a slide or press → / Space (← goes back).", "hint", wrap=True))
            split = QSplitter(Qt.Horizontal)
            left = QWidget()
            lv = QVBoxLayout(left)
            lv.setContentsMargins(0, 0, 0, 0)
            self.songs = QListWidget()
            for it in self.snap.playlist.get("items", []):
                if it.get("type") == "header":
                    h = QListWidgetItem(it["id"]["name"])
                    h.setFlags(Qt.NoItemFlags)
                    self.songs.addItem(h)
                elif (pi := it.get("presentation_info")) and pi["presentation_uuid"] in self.snap.presentations:
                    s = QListWidgetItem("   " + it["id"]["name"])
                    s.setData(Qt.UserRole, (pi["presentation_uuid"], pi.get("arrangement_uuid") or "", it["id"]["name"]))
                    self.songs.addItem(s)
            self.songs.currentItemChanged.connect(lambda it, _o: it and it.data(Qt.UserRole) and self.open_song(*it.data(Qt.UserRole)))
            self.slides = QListWidget()
            self.slides.setViewMode(QListView.IconMode)
            self.slides.setIconSize(QSize(208, 117))
            self.slides.setGridSize(QSize(228, 172))
            self.slides.setResizeMode(QListView.Adjust)
            self.slides.setMovement(QListView.Static)
            self.slides.setWordWrap(True)
            self.slides.itemClicked.connect(lambda it: self.go_live(self.slides.row(it)))
            sv = QSplitter(Qt.Horizontal)
            sv.addWidget(self.songs)
            sv.addWidget(self.slides)
            sv.setSizes([260, 700])
            lv.addWidget(sv)
            split.addWidget(left)

            right = QWidget()
            rv = QVBoxLayout(right)
            rv.setContentsMargins(0, 0, 0, 0)
            self.video = QVideoWidget()
            self.video.setMinimumHeight(260)
            rv.addWidget(self.video, 3)
            bar = QHBoxLayout()
            self.play = QPushButton("Play")
            self.play.clicked.connect(self.toggle_play)
            self.seek = QSlider(Qt.Horizontal)
            self.seek.sliderMoved.connect(lambda ms: self.player.setPosition(ms))
            self.clock = label("0:00:00")
            self.use_audio = QCheckBox("Audio backup cues")
            self.use_audio.setChecked(True)
            for w in (self.play, self.seek, self.clock, self.use_audio):
                bar.addWidget(w, 1 if w is self.seek else 0)
            rv.addLayout(bar)
            self.on_air = label("ON AIR: –")
            self.on_air.setStyleSheet("font-size: 26px; font-weight: 600; color: #ff5a4f;")
            self.preview = label("")
            self.preview.setStyleSheet("font-size: 15px; color: #8fd18f;")
            rv.addWidget(self.on_air)
            rv.addWidget(self.preview)
            self.log = QListWidget()
            rv.addWidget(self.log, 2)
            save = QPushButton("Save log")
            save.clicked.connect(self.save_log)
            rv.addWidget(save, 0, Qt.AlignRight)
            split.addWidget(right)
            split.setSizes([900, 600])
            v.addWidget(split, 1)

            self.player = QMediaPlayer(self)
            self.out = QAudioOutput(self)
            self.player.setAudioOutput(self.out)
            self.player.setVideoOutput(self.video)
            self.player.durationChanged.connect(self.seek.setMaximum)
            self.player.positionChanged.connect(lambda ms: self.seek.isSliderDown() or self.seek.setValue(ms))
            if media:
                self.player.setSource(QUrl.fromLocalFile(str(Path(media).resolve())))
                self.audio_ready.connect(self._audio_ready)
                threading.Thread(target=lambda: self.audio_ready.emit(decode_audio(media)), daemon=True).start()
            else:
                self.play.setEnabled(False)

            for keys, step in (((Qt.Key_Right, Qt.Key_Space), 1), ((Qt.Key_Left,), -1)):
                for k in keys:
                    QShortcut(QKeySequence(k), self, activated=lambda s=step: self.step(s))
            # the app's own watcher, polling the fake ProPresenter: the same path the app takes live
            self.slide_seen.connect(lambda a: self.engine.slide(a[0], a[1], a[4], a[2], a[3], self.now()))
            self.watch = director.ProPresenterWatch(f"127.0.0.1:{self.fake.port}", lambda *a: self.slide_seen.emit(a))
            self.watch.start()
            self.timer = QTimer(self, interval=100, timeout=self.tick)
            self.timer.start()

        # ---- clock: the recording's position (pauses with it), or wall time without a recording
        def now(self):
            return self.player.position() / 1000 if media else time.monotonic() - self.t0

        def toggle_play(self):
            playing = self.player.playbackState() == QMediaPlayer.PlayingState
            self.player.pause() if playing else self.player.play()
            self.play.setText("Play" if playing else "Pause")

        def _audio_ready(self, a):
            self.audio = a
            self.engine.log(self.now(), "audio decoded" if a is not None else "audio could not be decoded (is ffmpeg installed?)")

        # ---- operator
        def open_song(self, uuid, arr, name):
            got = self.pp.presentation(uuid, arr)
            if not got:
                return
            origins = slide_origins(self.snap.presentations[uuid], arr)
            self.song = (uuid, arr, name, got[1], origins)
            self.slides.clear()
            raw = self.snap.presentations[uuid].get("presentation", self.snap.presentations[uuid])
            colors = {g.get("name"): g.get("color") or {} for g in raw.get("groups", [])}
            for i, (_gi, group, text, _key) in enumerate(director.flatten(got[1])):
                line = text.strip().splitlines()[0] if text.strip() else ""
                it = QListWidgetItem(f"{i + 1}. {group}\n{line[:40]}")
                if i < len(origins) and (img := self.snap.thumb(uuid, origins[i])):
                    px = QPixmap()
                    px.loadFromData(img)
                    it.setIcon(QIcon(px))
                c = colors.get(group) or {}
                if c:
                    it.setBackground(QColor.fromRgbF(c.get("red", 0), c.get("green", 0), c.get("blue", 0), 0.35))
                self.slides.addItem(it)

        def go_live(self, i):
            if self.song and 0 <= i < self.slides.count():
                self.slides.setCurrentRow(i)
                self.fake.set_live(self.song[0], self.song[1], i)

        def step(self, d):
            self.go_live(self.slides.currentRow() + d)

        # ---- director loop
        def tick(self):
            now = self.now()
            if now < self.last_now - 0.5 or now > self.last_now + 5:  # seek: start the director and audio afresh
                self.engine.reset()
                self.cues, self.fed = director.AudioCues(RATE), int(now * RATE)
                self.engine.log(now, "seek: director reset")
            self.last_now = now
            if self.audio is not None and self.use_audio.isChecked():
                end = min(int(now * RATE), len(self.audio))
                if end > self.fed:
                    self.cues.feed(self.audio[self.fed:end])
                    self.fed = end
                    while kind := self.cues.poll():
                        self.engine.audio_cue(kind, now)
            else:
                self.fed = int(now * RATE)
            self.engine.tick(now)
            self.on_air.setText("ON AIR: " + self.engine.on_air(now))
            self.preview.setText(self.engine.preview(now))
            self.clock.setText(f"{int(now // 3600)}:{int(now % 3600 // 60):02d}:{int(now % 60):02d}")
            new = self.engine.lines[self.log.count():]
            if new:
                self.log.addItems(new)
                self.log.scrollToBottom()

        def save_log(self):
            path = Path(folder) / f"sim-log-{time.strftime('%Y%m%d-%H%M%S')}.txt"
            path.write_text("\n".join(self.engine.lines) + "\n", encoding="utf-8")
            self.engine.log(self.now(), f"log saved to {path}")

        def closeEvent(self, e):
            self.watch.stop()
            self.fake.close()
            super().closeEvent(e)

    app = QApplication.instance() or QApplication(sys.argv)
    app.setStyle("Fusion")
    app.setPalette(dark_palette())
    app.setStyleSheet(STYLE)
    w = SimWindow()
    w.show()
    return app, w


def main():
    ap = argparse.ArgumentParser(description="Rehearse the auto director with a ProPresenter snapshot and a recording.")
    ap.add_argument("snapshot", help="folder made by ptztracker/pp_snapshot.py")
    ap.add_argument("--media", help="the service recording (video or audio)")
    ap.add_argument("--port", type=int, default=49163, help="fake ProPresenter port (default 49163, like the real one)")
    a = ap.parse_args()
    app, _w = run(a.snapshot, a.media, a.port)
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
