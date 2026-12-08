#!/usr/bin/env bash
# Sets up the Python environment on first run, then starts PTZ Tracker (Mac and Linux).
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null; then
    # Fedora's uv has Python downloads set to manual, so fetch 3.12 explicitly (no-op if already there)
    uv python install 3.12 && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -r requirements.txt || exit 1
  elif command -v python3.12 >/dev/null; then
    python3.12 -m venv .venv && .venv/bin/python -m pip install -r requirements.txt || exit 1
  else
    case "$(uname -s)" in
      Darwin) echo "Install uv first: brew install uv" ;;
      *) echo "Install uv first: sudo dnf install uv   (or: sudo dnf install python3.12)" ;;
    esac
    exit 1
  fi
fi
# Linux: NDI|HX video (the camera's H.264) needs FFmpeg 7's libavcodec next to libndi; built once, then kept in the venv
if [ "$(uname -s)" = Linux ]; then
  # cyndilib carries libndi twice (cyndilib.libs/ is the one it loads); put the decoder beside every copy
  missing=$(find .venv -name 'libndi*.so*' -exec dirname {} \; | sort -u | while read -r d; do [ -e "$d/libavcodec.so.61" ] || echo "$d"; done)
  if [ -n "$missing" ]; then
    packaging/linux/ffmpeg_ndi.sh $missing || echo "Without it, NDI|HX cameras show 'Video decoder not found'."
  fi
fi
exec .venv/bin/python -m ptztracker "$@"
