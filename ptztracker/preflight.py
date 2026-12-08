"""Preflight: one list of green / amber / red checks to run before a service.

`snapshot` is plain data read from the window on the GUI thread; `run_checks` adds the network probes (which can
block for a couple of seconds) and is meant to run on a worker thread. No Qt here, so it is easy to test."""
import socket
from dataclasses import dataclass

OK, WARN, FAIL, SKIP = "ok", "warn", "fail", "skip"
_RANK = {SKIP: 0, OK: 1, WARN: 2, FAIL: 3}


@dataclass
class Check:
    name: str
    level: str
    detail: str


def tcp_ok(host, port, timeout=1.5):
    if not host:
        return False
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except (OSError, ValueError):
        return False


def split_addr(addr, default_port):
    """"host:port" or "host" -> (host, port)."""
    a = (addr or "").strip()
    for pre in ("http://", "https://", "ws://", "wss://"):
        if a.startswith(pre):
            a = a[len(pre):]
    a = a.split("/")[0]
    if a.count(":") == 1:
        host, port = a.split(":")
        try:
            return host, int(port)
        except ValueError:
            return host, default_port
    return a, default_port


def worst(checks):
    return max((c.level for c in checks), key=_RANK.get, default=SKIP)


def run_checks(s, tcp=tcp_ok, pp_version=None):
    """s: dict from MainWindow._preflight_snapshot(). tcp(host, port) and pp_version(addr) are the probes."""
    out = []

    if not s.get("connected"):
        out.append(Check("Camera connection", FAIL, "Not connected. Press Connect."))
    else:
        out.append(Check("Camera connection", OK, s.get("source_name") or "Connected"))

    fps, age = s.get("fps") or 0.0, s.get("frame_age")
    if not s.get("connected"):
        out.append(Check("Video", SKIP, "Connect first"))
    elif age is None or age > 2.0:
        out.append(Check("Video", FAIL, "No picture coming in"))
    elif fps < 15:
        out.append(Check("Video", WARN, f"{fps:.0f} fps: tracking will lag. Close other heavy apps or use a lower NDI quality."))
    else:
        out.append(Check("Video", OK, f"{fps:.0f} fps"))

    ip = s.get("camera_ip")
    if not ip:
        out.append(Check("Camera IP", WARN, "Not set: no presets, picture settings or stage return"))
    elif s.get("position_fresh"):
        out.append(Check("Camera IP", OK, f"{ip} answers, position readout live"))
    elif tcp(ip, 80):
        out.append(Check("Camera IP", WARN, f"{ip} answers but no position readout. Check the camera login in Settings."))
    else:
        out.append(Check("Camera IP", FAIL, f"{ip} does not answer"))

    prov = s.get("detector") or ""
    if "CPU" in prov and s.get("gpu_expected"):
        out.append(Check("Head detection", WARN, "Running on the CPU: slower, and competes with the stream"))
    else:
        out.append(Check("Head detection", OK, prov.replace("ExecutionProvider", "") or "Ready"))

    if not s.get("stage_saved"):
        out.append(Check("Stage shot", WARN, "No stage drawn: the camera will not return by itself if it loses the speaker"))
    elif not s.get("stage_enabled"):
        out.append(Check("Stage shot", WARN, f"Saved as preset {s.get('stage_preset')}, but the stage boundary is off"))
    else:
        out.append(Check("Stage shot", OK, f"Preset {s.get('stage_preset')}"))

    pp = s.get("propresenter")
    if not pp:
        out.append(Check("ProPresenter", SKIP, "No address set (Planner → ProPresenter)"))
    else:
        ver = pp_version(pp) if pp_version else None
        if ver:
            out.append(Check("ProPresenter", OK, f"{pp} · {ver}"))
        elif tcp(*split_addr(pp, 50001)):
            out.append(Check("ProPresenter", WARN, f"{pp} answers but not its API. Turn on Settings → Network in ProPresenter (7.9+)."))
        else:
            out.append(Check("ProPresenter", FAIL, f"{pp} does not answer"))

    gs = s.get("gostream_ip")
    if not gs:
        out.append(Check("GoStream", SKIP, "No address set"))
    elif tcp(gs, 19010):
        out.append(Check("GoStream", OK, gs))
    else:
        out.append(Check("GoStream", FAIL if s.get("director_used") else WARN, f"{gs} does not answer: the auto director cannot cut"))

    gt = s.get("gs_tally")
    if gt is None:
        pass
    elif not gt.get("enabled"):
        out.append(Check("On-air tally", SKIP, "Off (Settings → Switcher)"))
    elif gt.get("connected"):
        out.append(Check("On-air tally", OK, gt.get("detail") or "The switcher reports its program"))
    else:
        out.append(Check("On-air tally", WARN, (gt.get("detail") or "No program from the switcher")
                         + ". The ON AIR ring falls back to the auto director's guess."))

    if s.get("remote_enabled"):
        out.append(Check("Phone remote", OK if s.get("remote_running") else FAIL,
                         s.get("remote_url") or ("Running" if s.get("remote_running") else "Server did not start")))
    return out
