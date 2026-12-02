"""Save ProPresenter's active playlist (every song, all arrangements, slide thumbnails) for offline planning.

    python -m ptztracker.pp_snapshot 192.168.254.120:49163 sim/2026-11-29      (a folder)
    python -m ptztracker.pp_snapshot 192.168.254.120:49163 practice.zip        (one file to send)

GETs only: safe while ProPresenter is live. The Director planner's "Open snapshot" and ptztracker.sim read it back
as a fake ProPresenter.
"""
import json
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

from .director import ProPresenter


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def thumbnail(pp, uuid, i):
    try:
        with urllib.request.urlopen(f"{pp.base}/v1/presentation/{uuid}/thumbnail/{i}?quality=320", timeout=5) as r:
            return r.read()
    except Exception:
        return None


def snapshot(address, out, log=print):
    """Write the snapshot to folder `out`, or to a zip if `out` ends in .zip. Returns the number of songs."""
    out = Path(out)
    if out.suffix.lower() == ".zip":
        with tempfile.TemporaryDirectory() as tmp:
            n = snapshot(address, tmp, log)
            shutil.make_archive(str(out.with_suffix("")), "zip", tmp)
        return n
    pp = ProPresenter(address)
    version = pp.get("/version")
    if not version:
        raise RuntimeError("ProPresenter did not answer. Check the address and that Network is on.")
    save(out / "version.json", version)
    active = pp.get("/v1/playlist/active")
    pl = ((active or {}).get("presentation") or {}).get("playlist")
    if not pl:
        raise RuntimeError("No active playlist in ProPresenter. Click a song in today's playlist first.")
    save(out / "playlist_active.json", active)
    playlist = pp.get(f"/v1/playlist/{pl['uuid']}", timeout=5)
    save(out / "playlist.json", playlist)
    done = set()
    for it in playlist["items"]:
        uuid = (it.get("presentation_info") or {}).get("presentation_uuid")
        if not uuid or uuid in done:
            continue
        done.add(uuid)
        d = pp.get(f"/v1/presentation/{uuid}", timeout=10)
        if not d:
            log(f"  ! could not read {it['id']['name']}")
            continue
        save(out / "presentations" / f"{uuid}.json", d)
        p = d.get("presentation", d)
        n = sum(len(g["slides"]) for g in p.get("groups", []))
        thumbs = 0
        for i in range(n):  # thumbnail index = slide order in the groups (no arrangement)
            if (img := thumbnail(pp, uuid, i)) is None:
                break
            (out / "thumbs" / uuid).mkdir(parents=True, exist_ok=True)
            (out / "thumbs" / uuid / f"{i}.jpg").write_bytes(img)
            thumbs += 1
        by_id = {g.get("uuid"): len(g["slides"]) for g in p.get("groups", [])}
        arrs = ", ".join(f"{a['id']['name']} {sum(by_id.get(g, 0) for g in a['groups'])}/{a.get('total_cues')}"
                         for a in p.get("arrangements", []))  # fmt: skip
        log(f"  {it['id']['name']}: {n} slides, {thumbs} thumbnails" + (f"; arrangements (slides/ProPresenter): {arrs}" if arrs else ""))
    log(f"Saved {len(done)} presentations to {out}")
    return len(done)


def unpack(path):
    """A snapshot folder for `path` (folder, or zip unpacked to a temp folder)."""
    path = Path(path)
    if path.is_dir():
        return path
    tmp = Path(tempfile.mkdtemp(prefix="pp_snapshot_"))
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():  # zip from someone else: no paths outside the folder
            if Path(name).is_absolute() or ".." in Path(name).parts:
                raise ValueError(f"bad path in snapshot zip: {name}")
        z.extractall(tmp)
    return tmp


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    try:
        snapshot(sys.argv[1], sys.argv[2])
    except RuntimeError as e:
        sys.exit(str(e))
