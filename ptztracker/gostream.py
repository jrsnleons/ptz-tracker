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


# ---------------------------------------------------------------- tally (reading the program input)
# GoStream Control asks with {"id": ..., "type": "get"} and the switcher reports pgmIndex / pvwIndex in the same
# framing, also on its own when they change (GoStream Control's pgmIndexChanged). The exact reply shape is read from
# GoStream Control's strings, not yet seen on the real switcher, so any message carrying pgmIndex is accepted.

def get_packet(cmd_id):
    body = json.dumps({"id": cmd_id, "type": "get", "value": []}, separators=(",", ":")).encode()
    head = bytes([0xEB, 0xA6, 0x00]) + (len(body) + 2).to_bytes(2, "little") + body
    return head + crc16_modbus(head).to_bytes(2, "little")


def parse_frames(buf):
    """Splits received bytes into JSON messages. Returns (messages, leftover bytes to keep for the next read).
    Junk before a frame start and frames with a bad CRC are skipped."""
    out = []
    while True:
        i = buf.find(b"\xEB\xA6\x00")
        if i < 0:
            return out, buf[-2:]  # a frame start may be split across reads
        buf = buf[i:]
        if len(buf) < 5:
            return out, buf
        n = int.from_bytes(buf[3:5], "little")  # json + crc
        if n < 2 or n > 1 << 20:
            buf = buf[1:]
            continue
        if len(buf) < 5 + n:
            return out, buf
        frame, buf = buf[:5 + n], buf[5 + n:]
        if crc16_modbus(frame[:-2]) != int.from_bytes(frame[-2:], "little"):
            logging.debug("GoStream: bad CRC, frame skipped")
            continue
        try:
            msg = json.loads(frame[5:-2].decode("utf-8"))
        except ValueError:
            continue
        if isinstance(msg, dict):
            out.append(msg)


def program_of(msg):
    """The 0-based program input a message reports, or None."""
    if msg.get("id") != "pgmIndex":
        return None
    v = msg.get("value")
    v = v[0] if isinstance(v, list) and v else v
    return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None


class TallyListener(threading.Thread):
    """Keeps one connection to the switcher and reports its program input.
    on_program(index or None) with the 0-based input; on_status(connected, detail). Both run on this thread."""

    ASK_EVERY = 2.0  # also a keepalive; the switcher's own change messages make it instant when it sends them
    RETRY = 3.0

    def __init__(self, ip, on_program, on_status, port=PORT):
        super().__init__(daemon=True, name="gostream-tally")
        self.ip, self.port = ip, port
        self.on_program, self.on_status = on_program, on_status
        self.stopped = threading.Event()
        self.program = None
        self.connected = False
        self.detail = "Connecting…"
        self._heard = 0.0

    def stop(self):
        self.stopped.set()

    def _status(self, connected, detail):
        if (connected, detail) != (self.connected, self.detail):
            self.connected, self.detail = connected, detail
            self.on_status(connected, detail)

    def _set_program(self, p):
        if p != self.program:
            self.program = p
            self.on_program(p)

    def run(self):
        import time

        while not self.stopped.is_set():
            try:
                with socket.create_connection((self.ip, self.port), timeout=2) as s:
                    s.settimeout(0.5)
                    self._status(True, "Connected, waiting for the program input…")
                    buf, asked, start = b"", 0.0, time.monotonic()
                    while not self.stopped.is_set():
                        now = time.monotonic()
                        if now - asked >= self.ASK_EVERY:
                            s.sendall(get_packet("pgmIndex"))
                            asked = now
                        try:
                            data = s.recv(4096)
                            if not data:
                                raise ConnectionError("the switcher closed the connection")
                            msgs, buf = parse_frames(buf + data)
                        except socket.timeout:
                            msgs = []
                        for m in msgs:
                            p = program_of(m)
                            if p is not None:
                                self._heard = now
                                self._status(True, f"Program: input {p + 1}")
                                self._set_program(p)
                        if self.program is None and now - start > 6:
                            self._status(True, "Connected, but the switcher reports no program input")
                        elif self.program is not None and now - self._heard > 8:
                            self._set_program(None)  # gone quiet: don't trust an old answer
                            self._status(True, "The switcher stopped reporting the program input")
            except OSError as e:
                self._set_program(None)
                self._status(False, f"No answer from {self.ip} ({e.__class__.__name__})")
            self.stopped.wait(self.RETRY)
        self._set_program(None)
