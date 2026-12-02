"""Save ProPresenter's active playlist (every song, all arrangements, slide thumbnails) for offline simulation.

    python -m tools.pp_snapshot 192.168.254.120:49163 sim/2026-11-29

GETs only: safe while ProPresenter is live. ptztracker.sim serves the folder back as a fake ProPresenter.
"""
import json
import sys
import urllib.request
from pathlib import Path

from ptztracker.director import ProPresenter


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=1), encoding="utf-8")


def thumbnail(pp, uuid, i):
    try:
        with urllib.request.urlopen(f"{pp.base}/v1/presentation/{uuid}/thumbnail/{i}?quality=320", timeout=5) as r:
            return r.read()
    except Exception:
        return None


def snapshot(address, out):
    pp, out = ProPresenter(address), Path(out)
    save(out / "version.json", pp.get("/version"))
    active = pp.get("/v1/playlist/active")
    pl = ((active or {}).get("presentation") or {}).get("playlist")
    if not pl:
        sys.exit("No active playlist in ProPresenter.")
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
            print(f"  ! could not read {it['id']['name']}")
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
        print(f"  {it['id']['name']}: {n} slides, {thumbs} thumbnails" + (f"; arrangements (slides/ProPresenter): {arrs}" if arrs else ""))
    print(f"Saved {len(done)} presentations to {out}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    snapshot(sys.argv[1], sys.argv[2])
