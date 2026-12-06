"""Director planner: a window to plan the camera shots for each song before the service.

Songs and their parts come from ProPresenter. Each part (and, if you want, each lyric slide) gets a shot; parts you
don't set use the suggested shot for their type. "Check plan" shows what the director will put on program.
Everything here is saved to the config straight away.
"""
import copy
import datetime
import json
import threading
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtMultimedia import QMediaDevices
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QGridLayout,
    QHBoxLayout,
    QHeaderView,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from . import director, pp_snapshot, sim
from .config import save_config
from .widgets import AMBER, INK, RAISED, EmptyHint, check_address, label, section

PRESET_COUNT = 100  # the CR-N300's presets; an unstored one has an empty name


def stored_presets(preset_name):
    """Preset numbers stored on the camera (they have a name); 1-20 while the camera's list is not known."""
    return [n for n in range(1, PRESET_COUNT + 1) if preset_name(n)] or list(range(1, 21))


def read_plans(path):
    """(plans, shots) from an exported plans file; raises ValueError if it is not one."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    plans, shots = data.get("director_plans"), data.get("shots", {})
    if not isinstance(plans, dict) or not all(isinstance(p, dict) for p in plans.values()) or not isinstance(shots, dict):
        raise ValueError("no camera plans in this file")
    return plans, {k: v for k, v in shots.items() if k in director.PART_TYPES}


class PlannerWindow(QWidget):
    fetched = Signal(object)  # (kind, result) from a background fetch

    def __init__(self, cfg, preset_name, on_change):
        super().__init__(None, Qt.Window)
        self.setWindowTitle("Director planner")
        self.resize(1100, 760)
        self.cfg, self.preset_name, self.on_change = cfg, preset_name, on_change
        self.dcfg = cfg["director"]
        self.song = None  # (uuid, name, parts)
        self.fake = None  # sim.FakeProPresenter while a snapshot is open
        self.save_timer = QTimer(self, singleShot=True, interval=800, timeout=lambda: save_config(self.cfg))
        self.fetched.connect(self._fetched)

        v = QVBoxLayout(self)
        v.setContentsMargins(16, 12, 16, 12)
        top = QHBoxLayout()
        self.addr = QLineEdit(self.dcfg["propresenter"])
        self.addr.setPlaceholderText("ProPresenter address, e.g. 192.168.254.50:50001")
        check_address(self.addr)
        self.addr.editingFinished.connect(self._addr_changed)
        load = QPushButton("Load songs")
        load.setObjectName("primary")
        load.clicked.connect(self.load_songs)
        active = QPushButton("Open live song")
        active.setToolTip("The song ProPresenter is showing now")
        active.clicked.connect(self.load_active)
        self.status = label("", "muted")
        top.addWidget(label("ProPresenter"))
        top.addWidget(self.addr, 1)
        top.addWidget(load)
        top.addWidget(active)
        more = QPushButton("Files")
        more.setObjectName("chip")
        more.setToolTip("Snapshots of ProPresenter's playlist, and plans to move between computers")
        menu = QMenu(more)
        menu.setToolTipsVisible(True)
        for text, tip, fn in (
            ("Save snapshot…", "Practice day: save today's playlist from ProPresenter to one file, to plan elsewhere", self.save_snapshot),
            ("Open snapshot…", "Plan from a saved snapshot, with no ProPresenter", self.open_snapshot),
            ("Export plans…", "Save every song's plan to a file, for another computer", self.export_plans),
            ("Import plans…", "Add plans from a file; songs in the file replace the same songs here", self.import_plans),
            ("Export training data…", "Every loaded song's slides with the camera shot on each, one JSON line per slide", self.export_training),
        ):
            menu.addAction(text, fn).setToolTip(tip)
        more.setMenu(menu)
        top.addWidget(more)
        v.addLayout(top)
        v.addWidget(self.status)

        split = QSplitter(Qt.Horizontal)
        self.songs = QListWidget()
        self.songs.setStyleSheet(f"QListWidget::item:selected {{ background: {RAISED}; color: {INK}; }}")  # no cream bar
        self.songs.currentItemChanged.connect(lambda it, _old: it and self.open_song(it.data(Qt.UserRole)))
        EmptyHint(self.songs, "No songs yet.\n\nType ProPresenter's address above and press Load songs, or open a snapshot from Files.")
        split.addWidget(self.songs)
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        song_row = QHBoxLayout()
        self.song_secs = self._secs_spin(None, "Setup's time", lambda v: self._value_changed("secs", None, v))
        self.song_secs.setEnabled(False)
        song_row.addWidget(label("This song's PTZ → PTZ move"))
        song_row.addWidget(self.song_secs)
        song_row.addWidget(label("Parts and lyric lines can set their own (fast songs: short, slow songs: long).", "hint"), 1)
        rv.addLayout(song_row)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Part / lyric", "Camera shot", "PTZ → PTZ move", "Gain"])
        self.tree.header().setStretchLastSection(False)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)  # lyrics get the room, not the time box
        self.tree.setColumnWidth(1, 220)
        self.tree.setColumnWidth(2, 150)
        self.tree.setColumnWidth(3, 130)
        self.tree.setSelectionMode(QAbstractItemView.NoSelection)  # a selected row went cream around its combos
        EmptyHint(self.tree, "Pick a song on the left to plan its camera shots.")
        rv.addWidget(self.tree, 3)
        rv.addLayout(section("Check plan"))
        self.check = QListWidget()
        self.check.setWordWrap(True)
        self.check.setSelectionMode(QAbstractItemView.NoSelection)
        EmptyHint(self.check, "Once a song is open, every camera switch in it is listed here to check.")
        rv.addWidget(self.check, 2)
        split.addWidget(right)
        split.setSizes([280, 800])
        v.addWidget(split, 1)

        v.addLayout(section("Suggested shot per part type (used where a song has no plan)"))
        grid = QGridLayout()
        self.default_combos = {}
        shots = self.defaults()
        for i, pt in enumerate(director.PART_TYPES):
            c = self._shot_combo(None, shots[pt])
            c.currentIndexChanged.connect(lambda _i, pt=pt, c=c: self._default_changed(pt, c.currentData()))
            self.default_combos[pt] = c
            grid.addWidget(label(director.PART_LABELS[pt]), i // 4 * 2, i % 4)
            grid.addWidget(c, i // 4 * 2 + 1, i % 4)
        v.addLayout(grid)

        v.addLayout(section("Setup"))
        row = QHBoxLayout()
        self.wide_spin = self._input_spin("wide_input")
        self.ptz_spin = self._input_spin("ptz_input")
        self.audio = QComboBox()
        self.audio.addItem("System default", "")
        for dev in QMediaDevices.audioInputs():
            self.audio.addItem(dev.description(), dev.description())
        i = self.audio.findData(self.dcfg["audio_device"])
        self.audio.setCurrentIndex(max(0, i))
        self.audio.currentIndexChanged.connect(lambda _i: self._set("audio_device", self.audio.currentData()))
        row.addWidget(label("Wide cam input"))
        row.addWidget(self.wide_spin)
        row.addSpacing(16)
        row.addWidget(label("PTZ input"))
        row.addWidget(self.ptz_spin)
        row.addSpacing(16)
        glide = QSpinBox()
        glide.setRange(2, 99)  # the camera's p.ptztime range
        glide.setSuffix(" s")
        glide.setValue(self.dcfg["glide_secs"])
        glide.setToolTip("PTZ shot to PTZ shot: the camera stays on air and takes this long to reach the next preset")
        glide.valueChanged.connect(lambda n: self._set("glide_secs", n))
        row.addWidget(label("PTZ → PTZ move"))
        row.addWidget(glide)
        row.addSpacing(16)
        row.addWidget(label("Worship audio in"))
        row.addWidget(self.audio, 1)
        v.addLayout(row)
        v.addWidget(label("Audio is the backup cue when ProPresenter is not set or not answering. F2 turns the director on and off.", "hint", wrap=True))

    # ---------------- setup
    def defaults(self):
        return dict(director.DEFAULT_SHOTS, **self.dcfg["shots"])

    def _input_spin(self, key):
        s = QSpinBox()
        s.setRange(1, 8)
        s.setValue(self.dcfg[key])
        s.valueChanged.connect(lambda n: self._set(key, n))
        return s

    def _set(self, key, value):
        self.dcfg[key] = value
        self._changed()

    def _changed(self):
        self.save_timer.start()
        self.on_change()

    def _addr_changed(self):
        if self.addr.text().strip() != self.dcfg["propresenter"]:
            self._close_snapshot()  # typed an address: back to the real ProPresenter
            self._set("propresenter", self.addr.text().strip())

    def _default_changed(self, pt, shot):
        self.dcfg["shots"][pt] = shot
        self._changed()
        if self.song:
            self.show_song(*self.song)

    def _moves(self):
        """Every move shot used in the plans or suggestions, so each combo can offer them again."""
        found = set(self.dcfg["shots"].values())
        for p in self.cfg["director_plans"].values():
            found |= set(p.get("parts", {}).values()) | set(p.get("slides", {}).values())
        return sorted(s for s in found if director.parse_move(s) or director.parse_zoom(s))

    def _shot_combo(self, first, current):
        c = QComboBox()
        if first:
            c.addItem(first, None)
        c.addItem("Wide", "wide")
        for n in stored_presets(self.preset_name):
            c.addItem(director.shot_name(n, self.preset_name), n)
        for m in self._moves():
            c.addItem(director.shot_name(m, self.preset_name), m)
        c.addItem("Hold (no switch)", "hold")
        c.addItem("New move (pan / slow zoom out)…", "new")
        self._select(c, current)
        c.prev = c.currentIndex()
        c.currentIndexChanged.connect(lambda _i, c=c: self._maybe_new_move(c))  # connected first: runs before the caller's
        c.setFocusPolicy(Qt.StrongFocus)
        return c

    def _select(self, c, shot):
        """Pick `shot` in combo c, adding a move this combo has not got yet."""
        i = c.findData(shot) if shot is not None else 0
        if i < 0 and (isinstance(shot, int) or director.parse_move(shot) or director.parse_zoom(shot)):  # e.g. a preset no longer stored
            i = c.count() - 2  # before Hold
            c.insertItem(i, director.shot_name(shot, self.preset_name), shot)
        c.setCurrentIndex(max(0, i))

    def _maybe_new_move(self, c):
        if c.currentData() != "new":
            c.prev = c.currentIndex()
            return
        shot = self._ask_move()
        c.blockSignals(True)
        self._select(c, shot) if shot else c.setCurrentIndex(c.prev)  # cancel: back to the old shot
        c.prev = c.currentIndex()
        c.blockSignals(False)
        # the caller's slot runs next on this same signal and reads currentData(): the move, or the old shot

    def _ask_move(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("New move")
        form = QFormLayout(dlg)
        form.addRow(label("PTZ goes to the first preset off air (or stays, if it is already there on air), is cut to,\n"
                          "then moves slowly to the second preset (audience pan: 14 → 15), or zooms out slowly\n"
                          "from where it is, with no second preset.", "hint"))  # fmt: skip
        then = QComboBox()
        then.addItems(["Move to a preset", "Slow zoom out"])
        spins = []
        for text, lo, hi, val in (("From preset", 1, PRESET_COUNT, 1), ("Then", 0, 0, 0), ("To preset", 1, PRESET_COUNT, 2), ("Over", 2, 99, 20)):
            if text == "Then":
                form.addRow(text, then)
                continue
            s = QSpinBox()
            s.setRange(lo, hi)  # 2-99 s: the camera's timed move
            s.setValue(val)
            if text == "Over":
                s.setSuffix(" s")
            form.addRow(text, s)
            spins.append(s)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow(buttons)
        then.currentIndexChanged.connect(lambda i: spins[1].setEnabled(i == 0))
        if dlg.exec() != QDialog.Accepted:
            return None
        if then.currentIndex() == 1:
            return director.zoom_out(spins[0].value(), spins[2].value())
        if spins[0].value() == spins[1].value():
            return None
        return director.move(*(s.value() for s in spins))

    def _secs_spin(self, current, blank, on_change, lo=1, hi=99, suffix=" s"):
        """Move time in seconds (the camera's timed move is 2-99 s), or with lo/hi/suffix the gain in dB.
        The lowest value means "not set here" and shows `blank`."""
        s = QSpinBox()
        s.setRange(lo, hi)
        s.setSuffix(suffix)
        s.setSpecialValueText(blank)
        s.setValue(lo if current is None else current)
        s.setFocusPolicy(Qt.StrongFocus)
        s.valueChanged.connect(lambda v: on_change(None if v == lo else v))
        return s

    def _gain_spin(self, current, blank, on_change):
        s = self._secs_spin(current, blank, on_change, lo=-1, hi=48, suffix=" dB")
        s.setToolTip("Gain while this shows (Canon API, manual gain), e.g. 12 dB on a dark slide; it goes back after")
        return s

    def _value_changed(self, key, sub, v):
        """key "secs" (whole song), "part_secs" / "part_gain" (sub = part key) or "slide_secs" / "slide_gain"
        (sub = slide index)."""
        plan = self.plan(name=self.song[1])
        if key.startswith("part_"):
            director.split_parts(plan, self.song[2])
        d = plan if sub is None else plan.setdefault(key, {})
        k = key if sub is None else sub
        if v is None:
            d.pop(k, None)
        else:
            d[k] = v
        self._plan_edited()

    # ---------------- ProPresenter (fetched off the UI thread)
    def _pp(self):
        self._addr_changed()
        if self.fake:
            return director.ProPresenter(f"127.0.0.1:{self.fake.port}")
        if not self.dcfg["propresenter"]:
            self.status.setText("Type ProPresenter's address first (ProPresenter > Settings > Network).")
            return None
        if ":" not in self.dcfg["propresenter"].split("//")[-1]:
            self.status.setText("Add ProPresenter's port, e.g. 192.168.254.120:49163 (ProPresenter > Settings > Network).")
            return None
        return director.ProPresenter(self.dcfg["propresenter"])

    def _bg(self, kind, fn):
        self.status.setText("Asking ProPresenter…")
        threading.Thread(target=lambda: self.fetched.emit((kind, fn())), daemon=True).start()

    def load_songs(self):
        if pp := self._pp():
            # the active playlist (today's service); whole library only if none is active
            self._bg("songs", lambda: pp.playlist() or ("library", pp.library()))

    def load_active(self):
        if pp := self._pp():
            def live():
                cur = pp.slide_index()
                arr = cur and pp.live_arrangement(cur[0])
                return cur and (director.plan_key(cur[0], arr), pp.presentation(cur[0], arr))
            self._bg("song", live)

    def open_song(self, uuid_arr):
        uuid, arr = uuid_arr
        if pp := self._pp():
            self._bg("song", lambda: (director.plan_key(uuid, arr), pp.presentation(uuid, arr)))

    # ---------------- snapshots and plan files: plan the day before, on another computer
    def save_snapshot(self):
        if self.fake or not self._pp():
            self.status.setText("Save snapshot needs the real ProPresenter: type its address above.")
            return
        day = datetime.date.today().isoformat()
        path, _ = QFileDialog.getSaveFileName(self, "Save ProPresenter snapshot", f"practice-{day}.zip", "Snapshot (*.zip)")
        if not path:
            return
        addr = self.dcfg["propresenter"]

        def run():
            try:
                n = pp_snapshot.snapshot(addr, path, log=lambda _line: None)
                return f"Saved {n} songs to {path}. Send this file to the camera director."
            except Exception as e:
                return f"Snapshot failed: {e}"
        self._bg("msg", run)

    def open_snapshot(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open ProPresenter snapshot", "", "Snapshot (*.zip)")
        if not path:
            return
        try:
            snap = sim.Snapshot(pp_snapshot.unpack(path))
        except Exception as e:
            self.status.setText(f"Not a snapshot file: {e}")
            return
        self._close_snapshot()
        self.fake = sim.FakeProPresenter(snap)
        self.setWindowTitle(f"Director planner — snapshot {Path(path).name}")
        self.load_songs()

    def _close_snapshot(self):
        if self.fake:
            self.fake.close()
            self.fake = None
            self.setWindowTitle("Director planner")

    def export_plans(self):
        day = datetime.date.today().isoformat()
        path, _ = QFileDialog.getSaveFileName(self, "Export plans", f"camera-plans-{day}.json", "Camera plans (*.json)")
        if not path:
            return
        data = {"ptz_tracker_plans": 1, "director_plans": self.cfg["director_plans"], "shots": self.dcfg["shots"]}
        try:
            Path(path).write_text(json.dumps(data, indent=1), encoding="utf-8")
        except OSError as e:
            self.status.setText(f"Could not save: {e}")
            return
        self.status.setText(f"Exported {len(self.cfg['director_plans'])} song plans to {path}.")

    def import_plans(self):
        path, _ = QFileDialog.getOpenFileName(self, "Import plans", "", "Camera plans (*.json)")
        if not path:
            return
        try:
            plans, shots = read_plans(path)
        except Exception as e:
            self.status.setText(f"Not a plans file: {e}")
            return
        self.cfg["director_plans"].update(plans)
        self.dcfg["shots"].update(shots)
        save_config(self.cfg)
        self.on_change()
        defaults = self.defaults()
        for pt, c in self.default_combos.items():
            c.blockSignals(True)
            self._select(c, defaults[pt])
            c.prev = c.currentIndex()
            c.blockSignals(False)
        if self.song:
            self.show_song(*self.song)
        self.status.setText(f"Imported {len(plans)} song plans from {Path(path).name}.")

    def export_training(self):
        songs = [(self.songs.item(r).data(Qt.UserRole), self.songs.item(r).text().removeprefix("● ")) for r in range(self.songs.count())]
        if not songs:
            self.status.setText("Load songs first (or open a snapshot): the export reads each song's slides.")
            return
        pp = self._pp()
        if not pp:
            return
        day = datetime.date.today().isoformat()
        path, _ = QFileDialog.getSaveFileName(self, "Export training data", f"camera-training-{day}.jsonl", "Training data (*.jsonl)")
        if not path:
            return
        plans, defaults = copy.deepcopy(self.cfg["director_plans"]), self.defaults()

        def run():
            n = 0
            try:
                with open(path, "w", encoding="utf-8") as f:
                    for (uuid, arr), name in songs:
                        got = pp.presentation(uuid, arr)
                        if not got:
                            continue
                        key = director.plan_key(uuid, arr)
                        for row in director.training_rows(got[0] or name, got[1], director.plan_for(plans, key), defaults, self.preset_name):
                            f.write(json.dumps({"song_key": key, **row}, ensure_ascii=False) + "\n")
                        n += 1
            except OSError as e:
                return f"Could not save: {e}"
            return f"Exported {n} of {len(songs)} songs (each slide with its camera shot) to {path}."
        self._bg("msg", run)

    def _fetched(self, got):
        kind, result = got
        if kind == "msg":
            self.status.setText(result)
            return
        if kind == "songs":
            source, result = result
            if not result:
                self.status.setText("ProPresenter did not answer, or its library is empty. Check the address and that Network is on.")
                return
            self.songs.blockSignals(True)
            self.songs.clear()
            for uuid, name, arr in result:
                it = QListWidgetItem(("● " if director.plan_for(self.cfg["director_plans"], director.plan_key(uuid, arr)) else "") + name)
                it.setData(Qt.UserRole, (uuid, arr))
                self.songs.addItem(it)
            self.songs.blockSignals(False)
            self.status.setText(f"{source}: {len(result)} items. ● = has a plan.")
        elif not result or not result[1]:
            self.status.setText("Could not read that song from ProPresenter.")
        else:
            uuid, (name, parts) = result
            self.show_song(uuid, name, parts)

    # ---------------- the plan
    def plan(self, uuid=None, name=""):
        uuid = uuid or self.song[0]
        plans = self.cfg["director_plans"]
        if uuid not in plans:  # first edit for this arrangement: start from the song's older plan, if any
            plans[uuid] = {"name": name, "parts": {}, "slides": {}, **copy.deepcopy(director.plan_for(plans, uuid))}
        return plans[uuid]

    def show_song(self, uuid, name, parts):
        self.song = (uuid, name, parts)
        self.status.setText(f"{name}: set a shot per part; open a part to change the shot at a lyric line.")
        plan = {"parts": {}, "slides": {}, **director.plan_for(self.cfg["director_plans"], uuid)}
        defaults = self.defaults()
        self.tree.clear()
        self.song_secs.blockSignals(True)
        self.song_secs.setValue(plan.get("secs") or 1)
        self.song_secs.blockSignals(False)
        self.song_secs.setEnabled(True)
        i = 0
        for g, key in zip(parts, director.part_keys(parts)):
            pt = director.part_type(g["name"])
            top = QTreeWidgetItem([f"{g['name'] or '(no group)'}   ·  {director.PART_LABELS[pt]}"])
            self.tree.addTopLevelItem(top)
            c = self._shot_combo(f"Suggested: {director.shot_name(defaults[pt], self.preset_name)}", director.part_get(plan["parts"], key))
            c.currentIndexChanged.connect(lambda _i, key=key, c=c: self._part_changed(key, c))
            self.tree.setItemWidget(top, 1, c)
            ps = self._secs_spin(director.part_get(plan.get("part_secs", {}), key), "Song's time",
                                 lambda v, key=key: self._value_changed("part_secs", key, v))  # fmt: skip
            self.tree.setItemWidget(top, 2, ps)
            pg = self._gain_spin(director.part_get(plan.get("part_gain", {}), key), "Camera's",
                                 lambda v, key=key: self._value_changed("part_gain", key, v))  # fmt: skip
            self.tree.setItemWidget(top, 3, pg)
            for text in g["slides"]:
                line = text.strip().splitlines()[0] if text.strip() else "(blank: music only)"
                child = QTreeWidgetItem([f"{i + 1}.  {line}"])
                child.setToolTip(0, text)
                top.addChild(child)
                sc = self._shot_combo("Same as part", plan["slides"].get(str(i)))
                sc.currentIndexChanged.connect(lambda _i, idx=i, sc=sc: self._slide_changed(idx, sc))
                self.tree.setItemWidget(child, 1, sc)
                ss = self._secs_spin(plan.get("slide_secs", {}).get(str(i)), "Part's time",
                                     lambda v, idx=str(i): self._value_changed("slide_secs", idx, v))  # fmt: skip
                self.tree.setItemWidget(child, 2, ss)
                sg = self._gain_spin(plan.get("slide_gain", {}).get(str(i)), "Part's",
                                     lambda v, idx=str(i): self._value_changed("slide_gain", idx, v))  # fmt: skip
                self.tree.setItemWidget(child, 3, sg)
                i += 1
        self.refresh_check()

    def _part_changed(self, key, combo):
        """key: this occurrence of the part ("Interlude#2"); repeats of a part each have their own shot."""
        plan = self.plan(name=self.song[1])
        director.split_parts(plan, self.song[2])
        shot = combo.currentData()
        if shot is None:
            plan["parts"].pop(key, None)
        else:
            plan["parts"][key] = shot
        self._plan_edited()

    def _slide_changed(self, idx, combo):
        plan = self.plan(name=self.song[1])
        shot = combo.currentData()
        if shot is None:
            plan["slides"].pop(str(idx), None)
        else:
            plan["slides"][str(idx)] = shot
        self._plan_edited()

    def _plan_edited(self):
        uuid = self.song[0]
        p = self.cfg["director_plans"][uuid]
        if not any(p.get(k) for k in ("parts", "slides", "secs", "part_secs", "slide_secs", "part_gain", "slide_gain")):
            del self.cfg["director_plans"][uuid]
        self.save_timer.start()
        self.refresh_check()

    def refresh_check(self):
        self.check.clear()
        if not self.song:
            return
        uuid, _name, parts = self.song
        plan = director.plan_for(self.cfg["director_plans"], uuid)
        seq, warnings = director.plan_sequence(parts, plan, self.defaults(), self.preset_name)
        for w in warnings:
            it = QListWidgetItem("⚠  " + w)
            it.setForeground(QColor(AMBER))
            self.check.addItem(it)
        flat, prev = director.flatten(parts), None
        for n, (i, gname, shot) in enumerate(seq, 1):
            line = f"{n}.  slide {i + 1}  {gname}  →  {director.shot_name(shot, self.preset_name)}"
            if director.parse_move(shot):
                line += "   (camera moves on wide, cuts, then glides on air)"
            elif z := director.parse_zoom(shot):
                there = director.is_ptz(prev) and director.rests_at(prev) == z[0]
                line += "   (zooms out slowly on air)" if there else "   (camera moves on wide, cuts, then zooms out slowly)"
            elif isinstance(shot, int) and director.is_ptz(prev):
                line += f"   (pans on air, {director.move_secs(flat, plan, i, self.dcfg['glide_secs'])} s)"
            elif isinstance(shot, int):
                line += "   (camera moves on wide, then cuts)"
            self.check.addItem(line)
            prev = shot
        if not seq:
            self.check.addItem("No switches in this song.")
