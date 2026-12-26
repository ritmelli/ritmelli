import http.server
import subprocess
import sys
import threading
import time

from ritmelli.machine import single_instance

GOOD = "ritmelli://session/saturday-0123456789abcdef"
EXPECTED = (
    "[0, 0, 2, 2] "
    """[('offer_session', b'{"invite": "saturday-0123456789abcdef"}'), """
    """('offer_session', b'{"invite": "saturday-0123456789abcdef"}'), """
    """('focus_window', b'{}')]"""
)
answers = iter([409, 200, 200])
asked = []


class App(http.server.BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        asked.append((self.path.rsplit("/", 1)[1], body))
        self.send_response(next(answers))
        self.send_header("Content-Length", "0")
        self.end_headers()

    def log_message(self, *_):
        pass


def serve():
    time.sleep(6)
    http.server.ThreadingHTTPServer(("127.0.0.1", 8799), App).serve_forever()


held = single_instance.claim(r"Local\Ritmelli-8799")
assert held is not None
threading.Thread(target=serve, daemon=True).start()
app = [sys.executable, "-m", "ritmelli.app", "--link"]
links = ([GOOD], [GOOD], [GOOD, "--microfone", "remove"], ["https://example.com/"])
codes = []
for each in links:
    start = time.monotonic()
    ended = subprocess.run([*app, *each], timeout=60, capture_output=True, text=True)
    codes.append(ended.returncode)
    spent = f"{time.monotonic() - start:.1f} s"
    print(each, ended.returncode, spent, repr(ended.stdout), repr(ended.stderr))
line = f"{codes} {asked}"
print(line)
assert line == EXPECTED
print("ITEM 2 PASS")
