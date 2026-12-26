"""Closes connections of the app in the middle of an answer, many times. cut.py <port>"""

import socket
import struct
import sys
import time

PORT = int(sys.argv[1])
HOST = f"Host: 127.0.0.1:{PORT}\r\n"
EVENTS = f"GET /api/events HTTP/1.1\r\n{HOST}\r\n".encode()
PAGE = f"GET /t/ritmelli/ HTTP/1.1\r\n{HOST}\r\n".encode()
BODY = f"POST /api/command/skip HTTP/1.1\r\n{HOST}Content-Type: application/json\r\nContent-Length: 90000\r\n\r\n{{".encode()


def cut(sent: bytes, read: bool, reset: bool) -> None:
    with socket.create_connection(("127.0.0.1", PORT), 5) as made:
        made.sendall(sent)
        if read:
            made.recv(64)
        if reset:
            made.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("hh" if sys.platform == "win32" else "ii", 1, 0))
    time.sleep(0.05)


times = 0
for sent in (EVENTS, PAGE, PAGE * 20, BODY, EVENTS[:40]):
    for read in (True, False):
        if read and sent in (BODY, EVENTS[:40]):
            continue
        for reset in (True, False):
            for _ in range(10):
                cut(sent, read, reset)
                times += 1
print(f"closed {times} connections in the middle")
