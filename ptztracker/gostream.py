"""GoStream switcher: press AUTO (preview to program) without GoStream Control.

Protocol read from GoStream Control v2.0.0 (Windows): TCP 19010, each command is
EB A6 00 | u16le(len(json) + 2) | json | u16le CRC-16/MODBUS of everything before it.
JSON is {"id": ..., "type": "set", "value": [...]}; pvwIndex takes the 0-based input.
"""
import json
import logging
import socket
import threading

PORT = 19010


def crc16_modbus(data):
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def packet(cmd_id, value=()):
    body = json.dumps({"id": cmd_id, "type": "set", "value": list(value)}, separators=(",", ":")).encode()
    head = bytes([0xEB, 0xA6, 0x00]) + (len(body) + 2).to_bytes(2, "little") + body
    return head + crc16_modbus(head).to_bytes(2, "little")


def _send(ip, data):
    try:
        with socket.create_connection((ip, PORT), timeout=2) as s:
            s.sendall(data)
    except OSError as e:
        logging.warning("GoStream %s: %s", ip, e)


def auto(ip):
    """The AUTO button: preview goes to program. Runs off the UI thread so a missing switcher never freezes the app."""
    # shortcut: new TCP connection per press; keep one open if the switcher is slow to accept
    threading.Thread(target=_send, args=(ip, packet("autoTransition")), daemon=True).start()


def cut_to(ip, input_number):
    """Put input_number (1-based, as printed on the switcher) on preview, then AUTO it to program."""
    data = packet("pvwIndex", [input_number - 1]) + packet("autoTransition")
    threading.Thread(target=_send, args=(ip, data), daemon=True).start()
