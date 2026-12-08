"""Sermon markers: chapter maths, YouTube text, the saved session and the window.

    .venv/bin/python -m tests.test_chapters
"""
import os
import sys
import tempfile
import time

os.environ["HOME"] = os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real config
for _k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):
    os.environ.pop(_k, None)
os.environ["PTZ_NO_UPDATE_CHECK"] = "1"

from ptztracker.chapters import Chapters, fmt

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


def main():
    check("times format as mm:ss, then h:mm:ss", fmt(65) == "01:05" and fmt(3725) == "1:02:05")

    c = Chapters()
    c.begin(1000.0)
    c.mark("Welcome", 1030.0)
    c.mark("Amazing Grace", 1300.0)
    c.mark("Sermon", 2500.0)
    c.mark("Response", 4700.0)
    check("YouTube text starts at 00:00 and counts from the start",
          c.youtube().splitlines() == ["00:00 Start", "00:30 Welcome", "05:00 Amazing Grace", "25:00 Sermon", "1:01:40 Response"], c.youtube())
    check("enough chapters: no warning", c.problems() == "")

    d = Chapters()
    d.mark("Intro", 500.0)
    d.mark("Song", 503.0)
    d.mark("Song 2", 600.0)
    check("first mark is 0:00 with no start, and marks < 10 s apart merge (later title wins)",
          d.youtube().splitlines() == ["00:00 Song", "01:40 Song 2"], d.youtube())
    check("fewer than three chapters warns", "three" in d.problems())
    check("the same title twice in a row is one mark", d.mark("Song 2", 610.0) is False and len(d.marks) == 3)
    check("an empty title gets a number", d.mark("", 700.0) and d.marks[-1][1] == "Chapter 4")

    path = os.path.join(tempfile.mkdtemp(), "x", "s.json")
    c.save(path)
    back = Chapters.load(path)
    check("the session saves and loads", back.youtube() == c.youtube())
    check("a missing or bad file loads empty", Chapters.load(path + "nope").marks == [] and Chapters.from_json("junk").marks == [])

    from PySide6.QtWidgets import QApplication
    from ptztracker import app as appmod
    from ptztracker import chapters_ui

    app = QApplication.instance() or QApplication([])
    w = appmod.MainWindow()
    ctl = w.chapters
    ctl.mark_now("Sermon")
    check("Mark sermon adds a chapter and saves the session", ctl.ch.marks[-1][1] == "Sermon" and os.path.exists(chapters_ui.session_path()))
    ctl._on_pp_name("Way Maker")
    check("a new ProPresenter presentation adds a chapter once a session runs", ctl.ch.marks[-1][1] == "Way Maker")
    ctl.cfg["from_propresenter"] = False
    ctl._on_pp_name("Announcements")
    check("...unless that is turned off", ctl.ch.marks[-1][1] == "Way Maker")
    check("F3 / F4 are bound to the marks", w.binds.short("chapter_mark") == "F3" and w.binds.short("sermon_mark") == "F4")

    class Link:
        stream_start = time.time() - 600
    w.links.link = Link()
    ctl._tick()
    check("OBS's stream start becomes the time base", ctl.ch.start == Link.stream_start)
    w.links.link = None

    ctl.open()
    win = ctl.window
    check("the window lists the marks", win.table.rowCount() == len(ctl.ch.marks) and "Way Maker" in win.preview.toPlainText())
    win.table.item(0, 1).setText("Message")
    check("renaming in the table renames the chapter", ctl.ch.marks[0][1] == "Message")
    win.table.selectRow(1)
    win._delete()
    check("delete removes the selected chapter", [n for _, n in ctl.ch.marks] == ["Message"])
    ctl.new_service()
    check("New service clears the marks", ctl.ch.marks == [] and win.table.rowCount() == 0)

    # last week's saved session is not picked up again
    old = Chapters()
    old.mark("Old", time.time() - 3 * 86400)
    old.save(chapters_ui.session_path())
    check("a stale session starts empty", chapters_ui.ChaptersControl(w).ch.marks == [])
    ctl.shutdown()
    w.worker.stop()

    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
