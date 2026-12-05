"""Run every tests/test_*.py script and report one line each.

Usage: python -m tests.run_all [test_name ...]

A script passes when it exits 0 and its last stdout line is exactly "all passed".
Never runs camera_stage_test.py or canon_probe.py (they need the real camera).
"""
import os
import pathlib
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).parent
ENV = {**os.environ, "QT_QPA_PLATFORM": "offscreen", "PYTHONIOENCODING": "utf-8", "PTZ_NO_UPDATE_CHECK": "1"}
if sys.platform.startswith("linux"):  # Qt's PipeWire audio segfaults with no PipeWire session (CI, ssh); tests need no sound
    ENV.setdefault("QT_AUDIO_BACKEND", "alsa")


def tail(text, n=20):
    return "\n".join("      " + line for line in text.splitlines()[-n:])


def run_one(name):
    """Run one script. Returns (passed, note, details to print on failure)."""
    start = time.time()
    try:
        p = subprocess.run([sys.executable, "-m", f"tests.{name}"], cwd=HERE.parent, env=ENV,
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                           encoding="utf-8", errors="replace", timeout=300)
    except subprocess.TimeoutExpired:
        return False, "timed out", ""
    lines = [x for x in p.stdout.splitlines() if x.strip()]
    ok = p.returncode == 0 and bool(lines) and lines[-1] == "all passed"
    fails = "\n".join("    " + x for x in lines if x.startswith("FAIL"))
    detail = f"{fails}\n    stdout:\n{tail(p.stdout)}\n    stderr:\n{tail(p.stderr)}"
    return ok, f"{time.time() - start:.1f} s" if ok else f"exit {p.returncode}", detail


def main():
    names = sys.argv[1:] or sorted(f.stem for f in HERE.glob("test_*.py"))
    failed = []
    for name in names:
        ok, note, detail = run_one(name)
        print(f"{'PASS' if ok else 'FAIL'}  {name}  ({note})", flush=True)
        if not ok:
            failed.append(name)
            print(detail, flush=True)
    print(f"ALL {len(names)} PASSED" if not failed else f"{len(failed)} OF {len(names)} FAILED: {', '.join(failed)}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
