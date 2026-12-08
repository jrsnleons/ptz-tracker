"""Test package. Printing check names with → or – must not crash a Windows (cp1252) console."""
import sys

for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf-8", errors="replace")
