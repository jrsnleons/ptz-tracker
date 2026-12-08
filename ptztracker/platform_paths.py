"""Per-OS locations for settings, logs and bundled files, plus the camera backend."""
import os
import sys

IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform.startswith("win")
IS_LINUX = sys.platform.startswith("linux")
APP_NAME = "PTZ Tracker"


def config_dir():
    if IS_WIN:
        return os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
    if IS_MAC:
        return os.path.expanduser(f"~/Library/Application Support/{APP_NAME}")
    return os.path.join(os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config"), APP_NAME)


def log_dir():
    if IS_WIN:
        return os.path.join(os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), APP_NAME, "Logs")
    if IS_MAC:
        return os.path.expanduser(f"~/Library/Logs/{APP_NAME}")
    return os.path.join(os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state"), APP_NAME)


def resource_dir():
    """Folder holding the bundled models/ and assets/ (repo root when running from source)."""
    if getattr(sys, "frozen", False):
        if IS_MAC:  # inside the .app they sit in Contents/Resources
            return os.path.join(os.path.dirname(sys.executable), "..", "Resources")
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")


def bundled_models_dir():
    """Folder holding head_640_v8s.onnx."""
    if getattr(sys, "frozen", False):
        if IS_MAC:  # inside the .app the model sits in Contents/Resources
            return os.path.join(os.path.dirname(sys.executable), "..", "Resources", "models")
        return os.path.join(getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)), "models")
    return os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "models")


def webcam_backends():
    """Capture backends to try for a webcam index, best first."""
    import cv2

    if IS_MAC:
        return [cv2.CAP_AVFOUNDATION]
    if IS_WIN:  # DirectShow suits most USB cameras and capture cards; Media Foundation covers the rest
        return [cv2.CAP_DSHOW, cv2.CAP_MSMF, cv2.CAP_ANY]
    return [cv2.CAP_ANY]


def onnx_providers():
    """Best execution providers first; CPU always last. Filtered to what this onnxruntime build has."""
    if IS_MAC:
        wanted = ["CoreMLExecutionProvider", "CPUExecutionProvider"]
    elif IS_WIN:  # DirectML runs on any DX12 GPU (NVIDIA / AMD / Intel)
        wanted = ["DmlExecutionProvider", "CPUExecutionProvider"]
    else:
        wanted = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    import onnxruntime as ort

    have = set(ort.get_available_providers())
    return [p for p in wanted if p in have] or ["CPUExecutionProvider"]


def preload_ndi_hx_decoder():
    """Linux: makes NDI|HX (H.264/HEVC) decoding work with the FFmpeg 7 build placed beside libndi.

    libndi dlopens libavcodec.so.61 from its own folder, but libavcodec then looks for its libavutil.so.59 only in
    the system folders and fails. Loading libavutil from libndi's folder first satisfies that by name.
    Returns the path loaded, or None (not Linux, or no decoder there). Never raises."""
    if not IS_LINUX:
        return None
    import ctypes
    import glob

    try:
        import cyndilib

        pkgs = os.path.dirname(os.path.dirname(os.path.abspath(cyndilib.__file__)))
        for d in sorted({os.path.dirname(p) for p in glob.glob(os.path.join(pkgs, "**", "libndi*.so*"), recursive=True)}):
            util = os.path.join(d, "libavutil.so.59")
            if os.path.exists(util) and os.path.exists(os.path.join(d, "libavcodec.so.61")):
                ctypes.CDLL(util, mode=ctypes.RTLD_GLOBAL)
                return util
    except Exception:
        import logging

        logging.getLogger(__name__).warning("could not load the NDI|HX decoder", exc_info=True)
    return None
