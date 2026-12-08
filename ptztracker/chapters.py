"""Sermon markers: chapter marks kept as wall-clock times, written out as YouTube chapters.

YouTube's rules: the first chapter starts at 0:00, there are at least three, each at least 10 s long. Times count
from the stream start (OBS's when the OBS link knows it, else the moment you pressed Start, else the first mark)."""
import json
import os
import time

MIN_GAP = 10.0  # seconds; YouTube ignores chapters shorter than this


def fmt(secs):
    secs = max(0, int(secs))
    h, m, s = secs // 3600, secs // 60 % 60, secs % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"


class Chapters:
    def __init__(self):
        self.start = None  # wall-clock stream start (time.time()), or None until known
        self.marks = []  # [[wall time, title]], sorted

    def begin(self, t=None):
        self.start = time.time() if t is None else t

    def mark(self, title, t=None):
        t = time.time() if t is None else t
        if self.start is None:
            self.start = t
        title = (title or "").strip() or f"Chapter {len(self.marks) + 1}"
        if self.marks and self.marks[-1][1] == title and t - self.marks[-1][0] < 60:
            return False  # the same thing again (a key pressed twice, a presentation re-taken)
        self.marks.append([t, title])
        self.marks.sort(key=lambda m: m[0])
        return True

    def rows(self):
        """[(seconds from start, title)] as shown and saved."""
        s = self.start or (self.marks[0][0] if self.marks else 0)
        return [(max(0.0, t - s), title) for t, title in self.marks]

    def youtube(self):
        """The text to paste into the YouTube description."""
        rows = self.rows()
        if not rows:
            return ""
        if rows[0][0] >= 1:
            rows.insert(0, (0.0, "Start"))
        out = []
        for secs, title in rows:
            if out and secs - out[-1][0] < MIN_GAP:
                out[-1] = (out[-1][0], title)  # too close: the later title wins, keeping the earlier time
            else:
                out.append((0.0 if not out else secs, title))
        return "\n".join(f"{fmt(s)} {t}" for s, t in out)

    def problems(self):
        """Why YouTube might not show these as chapters, or ""."""
        n = len(self.youtube().splitlines())
        return "" if n >= 3 or n == 0 else "YouTube needs at least three chapters, 10 s or more apart"

    # ---------------- saved session (survives a crash or restart mid-service)
    def to_json(self):
        return {"start": self.start, "marks": self.marks}

    @classmethod
    def from_json(cls, d):
        c = cls()
        if isinstance(d, dict):
            c.start = d.get("start") if isinstance(d.get("start"), (int, float)) else None
            c.marks = sorted([[float(t), str(n)] for t, n in d.get("marks", []) if isinstance(t, (int, float))], key=lambda m: m[0])
        return c

    def save(self, path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.to_json(), f, indent=1)
        os.replace(tmp, path)

    @classmethod
    def load(cls, path):
        try:
            with open(path, encoding="utf-8") as f:
                return cls.from_json(json.load(f))
        except (OSError, ValueError):
            return cls()
