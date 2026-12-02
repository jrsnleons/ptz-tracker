"""Director simulator: fake ProPresenter from a snapshot, the simulated director, and a window smoke test."""
import copy
import json
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ptztracker import config, director, sim  # noqa: E402

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


def make_snapshot(d):
    d = Path(d)
    (d / "presentations").mkdir(parents=True)
    (d / "thumbs" / "S1").mkdir(parents=True)
    w = lambda p, x: (d / p).write_text(json.dumps(x), encoding="utf-8")  # noqa: E731
    w("version.json", {"name": "sim", "api_version": "v1"})
    w("playlist_active.json", {"presentation": {"playlist": {"uuid": "P1", "name": "English Service", "index": 0}}})
    w("playlist.json", {"id": {"uuid": "P1", "name": "English Service"}, "items": [
        {"id": {"uuid": "H", "name": "WORSHIP"}, "type": "header"},
        {"id": {"uuid": "I1", "name": "Amazing Grace"}, "type": "presentation",
         "presentation_info": {"presentation_uuid": "S1", "arrangement_uuid": "A1"}}]})  # fmt: skip
    w("presentations/S1.json", {"presentation": {
        "id": {"uuid": "S1", "name": "Amazing Grace"},
        "groups": [{"name": "Verse", "uuid": "G1", "slides": [{"text": "a"}, {"text": "b"}]},
                   {"name": "Chorus", "uuid": "G2", "slides": [{"text": "c"}]},
                   {"name": "Bridge", "uuid": "G3", "slides": [{"text": "d"}]}],
        "arrangements": [{"id": {"uuid": "A1", "name": "Sunday"}, "groups": ["G2", "G1", "G3", "G2"]}]}})  # fmt: skip
    (d / "thumbs" / "S1" / "2.jpg").write_bytes(b"jpg")
    return d


def fake_server(folder):
    snap = sim.Snapshot(folder)
    fake = sim.FakeProPresenter(snap)
    pp = director.ProPresenter(f"127.0.0.1:{fake.port}")
    check("version answers", pp.get("/version")["name"] == "sim")
    check("playlist with its arrangement", pp.playlist() == ("English Service", [("S1", "Amazing Grace", "A1")]), pp.playlist())
    check("library lists the snapshot", pp.library() == [("S1", "Amazing Grace", "")], pp.library())
    names = [g["name"] for g in pp.presentation("S1", "A1")[1]]
    check("presentation in arrangement order", names == ["Chorus", "Verse", "Bridge", "Chorus"], names)
    check("nothing live yet", pp.slide_index() is None)
    fake.set_live("S1", "A1", 2)
    check("operator click sets the live slide", pp.slide_index() == ("S1", "Amazing Grace", 2), pp.slide_index())
    check("and the live arrangement", pp.live_arrangement("S1") == "A1")
    check("thumbnails by group-order index", fake.answer("/v1/presentation/S1/thumbnail/2")[0] == b"jpg")
    check("unknown path -> 404", fake.answer("/v1/nope")[0] is None)
    check("arrangement slide -> thumbnail index", sim.slide_origins(snap.presentations["S1"], "A1") == [2, 0, 1, 3, 2])
    fake.close()


def engine():
    cfg = copy.deepcopy(config.DEFAULT_CONFIG)
    cfg["director"]["glide_secs"] = 6
    cfg["preset_names"] = {"2": "Guitar"}
    cfg["director_plans"] = {"S1/A1": {"parts": {"Verse": 2, "Chorus": "wide", "Bridge": 3}, "slides": {}}}
    e = sim.Engine(lambda: cfg)
    parts = [{"name": n, "slides": s} for n, s in (("Chorus", ["c"]), ("Verse", ["a", "b"]), ("Bridge", ["d"]), ("Chorus", ["c"]))]
    for t in range(0, 300):  # 30 s at 10 Hz
        now = t / 10
        if t == 0:
            e.slide("S1/A1", "Amazing Grace", parts, 1, None, now)  # Verse -> PTZ 2
        if t == 150:
            e.slide("S1/A1", "Amazing Grace", parts, 3, 2, now)  # Bridge -> PTZ 3: on air already, so a glide
        if t == 250:
            e.slide("S1/A1", "Amazing Grace", parts, 4, 3, now)  # Chorus -> wide
        e.tick(now)
    log = "\n".join(e.lines)
    acts = [l.split("  ", 1)[1] for l in e.lines if "CUT" in l or "PTZ " in l and "cue" not in l]
    check("verse: wide first, PTZ moves off air, then cut to it",
          acts[:3] == ["CUT → WIDE   (GoStream input 2)", "PTZ moves to PTZ 2 Guitar off air", "CUT → PTZ 2 Guitar   (GoStream input 3)"], acts)  # fmt: skip
    check("bridge: glides on air with the set time", "PTZ glides on air to PTZ 3 (6 s)" in acts, acts)
    check("chorus: cut to wide", acts[-1] == "CUT → WIDE   (GoStream input 2)", acts)
    check("log lines carry the recording time", e.lines[0].startswith("0:00:00.0") and "slide 2 (Verse)" in e.lines[0], e.lines[0])
    check("on-air text", e.on_air(29.9) == "Wide", e.on_air(29.9))
    return log


def window(folder):
    sim.load_config = lambda: copy.deepcopy(config.DEFAULT_CONFIG)  # never the user's real config in tests
    app, w = sim.run(folder, None, 0)
    w.open_song("S1", "A1", "Amazing Grace")
    check("slides listed in arrangement order", w.slides.count() == 5 and w.slides.item(0).text().startswith("1. Chorus"), w.slides.count())
    w.go_live(1)
    end = time.monotonic() + 2
    while time.monotonic() < end and not any("slide 2" in l for l in w.engine.lines):
        app.processEvents()
        time.sleep(0.05)
    check("a click reaches the director through the watcher", any("slide 2 (Verse)" in l for l in w.engine.lines), w.engine.lines)
    w.step(1)
    end = time.monotonic() + 2
    while time.monotonic() < end and not any("slide 3" in l for l in w.engine.lines):
        app.processEvents()
        time.sleep(0.05)
    check("→ goes to the next slide", w.slides.currentRow() == 2 and any("slide 3" in l for l in w.engine.lines), w.engine.lines)
    w.close()


def planner_files(folder, tmp):
    """Practice day: snapshot to a zip; planner opens it offline; plans go out to a file and back in."""
    import zipfile

    from PySide6.QtWidgets import QApplication

    from ptztracker import planner_ui, pp_snapshot

    tmp = Path(tmp)
    fake = sim.FakeProPresenter(sim.Snapshot(folder))
    n = pp_snapshot.snapshot(f"127.0.0.1:{fake.port}", tmp / "practice.zip", log=lambda _l: None)
    fake.close()
    snap = sim.Snapshot(pp_snapshot.unpack(tmp / "practice.zip"))
    check("snapshot zip round trip", n == 1 and list(snap.presentations) == ["S1"])  # test snapshot has thumb 2 only; the copy stops at the first gap
    with zipfile.ZipFile(tmp / "evil.zip", "w") as z:
        z.writestr("../evil.txt", "x")
    try:
        pp_snapshot.unpack(tmp / "evil.zip")
        check("zip with ../ refused", False)
    except ValueError:
        check("zip with ../ refused", True)
    try:
        pp_snapshot.snapshot("127.0.0.1:1", tmp / "none.zip")
        check("no ProPresenter -> clear error", False)
    except RuntimeError:
        check("no ProPresenter -> clear error", not (tmp / "none.zip").exists())

    planner_ui.save_config = lambda cfg: None  # never the user's real config in tests
    app = QApplication.instance() or QApplication([])
    cfg = copy.deepcopy(config.DEFAULT_CONFIG)
    cfg["director"]["propresenter"] = "192.168.254.120:49163"
    w = planner_ui.PlannerWindow(cfg, lambda n: "", lambda: None)
    pick = lambda p: staticmethod(lambda *a, **k: (str(p), ""))  # noqa: E731
    planner_ui.QFileDialog.getOpenFileName = pick(tmp / "practice.zip")
    w.open_snapshot()
    end = time.monotonic() + 3
    while time.monotonic() < end and w.songs.count() == 0:
        app.processEvents()
        time.sleep(0.05)
    check("planner lists songs from the snapshot", w.songs.count() == 1 and "Amazing Grace" in w.songs.item(0).text())
    check("snapshot does not replace the real address", cfg["director"]["propresenter"] == "192.168.254.120:49163")

    cfg["director_plans"]["S1|A1"] = {"name": "Amazing Grace", "parts": {"Chorus": 3}, "slides": {}}
    cfg["director"]["shots"]["verse"] = 5
    planner_ui.QFileDialog.getSaveFileName = pick(tmp / "plans.json")
    w.export_plans()
    w._close_snapshot()
    w.close()
    church = copy.deepcopy(config.DEFAULT_CONFIG)
    church["director_plans"]["OTHER"] = {"name": "Other", "parts": {"Verse": 2}, "slides": {}}
    w2 = planner_ui.PlannerWindow(church, lambda n: "", lambda: None)
    planner_ui.QFileDialog.getOpenFileName = pick(tmp / "plans.json")
    w2.import_plans()
    check("import adds plans and keeps the church's own", set(church["director_plans"]) == {"S1|A1", "OTHER"}, church["director_plans"])
    check("import brings suggested shots", church["director"]["shots"].get("verse") == 5)
    (tmp / "bad.json").write_text("[1, 2]", encoding="utf-8")
    planner_ui.QFileDialog.getOpenFileName = pick(tmp / "bad.json")
    w2.import_plans()
    check("bad plans file refused", w2.status.text().startswith("Not a plans file") and len(church["director_plans"]) == 2)
    w2.close()


def main():
    with tempfile.TemporaryDirectory() as d:
        folder = make_snapshot(Path(d) / "snap")
        fake_server(folder)
        engine()
        window(folder)
        planner_files(folder, d)
    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
