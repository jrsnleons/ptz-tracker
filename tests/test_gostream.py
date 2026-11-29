"""GoStream packet framing and AUTO send against a local fake switcher.

    .venv/bin/python -m tests.test_gostream
"""
import socket
import sys
import threading

from ptztracker import gostream

ok = True


def check(name, cond, detail=""):
    global ok
    ok &= bool(cond)
    print(("PASS" if cond else "FAIL") + f"  {name}" + (f" ({detail})" if detail and not cond else ""))


def main():
    check("CRC-16/MODBUS check value", gostream.crc16_modbus(b"123456789") == 0x4B37)
    p = gostream.packet("pvwIndex", [2])
    body = b'{"id":"pvwIndex","type":"set","value":[2]}'
    check("header EB A6 00 + len(json)+2", p[:5] == bytes([0xEB, 0xA6, 0, len(body) + 2, 0]))
    check("json body", p[5:-2] == body)
    check("crc over header+json, little endian", int.from_bytes(p[-2:], "little") == gostream.crc16_modbus(p[:-2]))

    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen(1)
    gostream.PORT = srv.getsockname()[1]
    got = []
    def accept():
        c, _ = srv.accept()
        with c:
            while d := c.recv(4096):
                got.append(d)
    t = threading.Thread(target=accept)
    t.start()
    gostream.auto("127.0.0.1")
    t.join(3)
    data = b"".join(got)
    check("auto sends one AUTO command", data == gostream.packet("autoTransition"), data)
    print("all passed" if ok else "SOME FAILED")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
