"""Preset pictures: a small JPEG of each preset's shot, so the grid shows what a slot will recall."""
import logging
import os

import cv2

from . import platform_paths

log = logging.getLogger("ptztracker")

SIZE = (320, 180)


def thumb_dir():
    return os.path.join(platform_paths.config_dir(), "preset-pictures")


def thumb_path(n):
    return os.path.join(thumb_dir(), f"preset-{int(n)}.jpg")


def has_thumb(n):
    return os.path.isfile(thumb_path(n))


def save_thumb(frame, n):
    """Saves a BGR frame as preset n's picture. Returns the path, or None if it could not be written."""
    if frame is None or getattr(frame, "size", 0) == 0:
        return None
    try:
        os.makedirs(thumb_dir(), exist_ok=True)
        small = cv2.resize(frame, SIZE, interpolation=cv2.INTER_AREA)
        path = thumb_path(n)
        tmp = path + ".tmp.jpg"
        if not cv2.imwrite(tmp, small, [cv2.IMWRITE_JPEG_QUALITY, 80]):
            return None
        os.replace(tmp, path)  # never leave a half-written picture
        return path
    except Exception:
        log.exception("could not save the picture for preset %s", n)
        return None


def delete_thumb(n):
    try:
        os.remove(thumb_path(n))
    except OSError:
        pass
