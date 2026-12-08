"""Grabs one frame from the PTZ camera over NDI, to debug NDI|HX decoding on Linux.

    LD_DEBUG=libs .venv/bin/python tools/ndi_probe.py 2>&1 | grep -E "^frame|avcodec|avutil|ndihx|error"
"""
import sys, time
sys.path.insert(0, __import__("os").path.join(__import__("os").path.dirname(__file__), ".."))
from ptztracker.sources import NDIFinder, NDISource
f = NDIFinder()
for _ in range(50):
    names = f.names()
    if any("PTZ_CAM" in n for n in names):
        break
    time.sleep(0.2)
name = next(n for n in f.names() if "PTZ_CAM" in n)
print("source:", name, flush=True)
s = NDISource(f, name)
t = time.time()
while time.time() - t < 8:
    fr = s.read(0.5)
    if fr is not None:
        print("frame", fr.shape, "mean", round(float(fr.mean()), 1), flush=True)
        break
s.close()
