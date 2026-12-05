"""Settings file: a broken config.json is kept aside (not overwritten with defaults), and saves are all-or-nothing.

    python -m tests.test_config
"""
import json
import os
import sys
import tempfile

os.environ["HOME"] = os.environ["APPDATA"] = os.environ["LOCALAPPDATA"] = tempfile.mkdtemp()  # never touch the real config
for _k in ("XDG_CONFIG_HOME", "XDG_STATE_HOME"):  # Linux reads these before HOME
    os.environ.pop(_k, None)

from ptztracker import config

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


def main():
    cfg = config.load_config()
    check("no file: defaults", cfg["preset_names"] == {} and not os.path.exists(config.CONFIG_PATH))

    cfg["preset_names"] = {"3": "Pulpit"}
    config.save_config(cfg)
    check("save then load keeps values", config.load_config()["preset_names"] == {"3": "Pulpit"})
    check("no temp file left behind", not os.path.exists(config.CONFIG_PATH + ".tmp"))

    with open(config.CONFIG_PATH) as f:
        good = f.read()
    with open(config.CONFIG_PATH, "w") as f:
        f.write(good[: len(good) // 2])  # a crash mid-write used to leave this
    cfg = config.load_config()
    check("a half-written file falls back to defaults", cfg["preset_names"] == {})
    bad = config.CONFIG_PATH + ".bad"
    check("and is kept as config.json.bad", os.path.exists(bad) and open(bad).read() == good[: len(good) // 2])
    config.save_config(cfg)
    check("the next save does not touch the kept copy", open(bad).read() == good[: len(good) // 2])

    with open(config.CONFIG_PATH, "w") as f:
        json.dump({"tracking": None}, f)
    check("a wrong type inside does not crash the start", config.load_config()["tracking"]["speed"] > 0)

    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
