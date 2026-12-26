import http.server
import ssl
import threading
from pathlib import Path
from typing import ClassVar

import certifi
import pytest

from ritmelli.kernel import Event
from ritmelli.ports.http import run
from ritmelli.ports.http.effects import Post, Posted, PostFailed

BODY = b'{"seen": 1}'
PLANTED_ROOT = """-----BEGIN CERTIFICATE-----
MIIBgTCCASagAwIBAgIUSlPNm3RkwkLrO01S3t9JNxbJ5+AwCgYIKoZIzj0EAwIw
HTEbMBkGA1UEAwwSUml0bWVsbGkgdGVzdCByb290MCAXDTI2MTEyOTEwNTUzMFoY
DzIxMjYxMTA1MTA1NTMwWjAdMRswGQYDVQQDDBJSaXRtZWxsaSB0ZXN0IHJvb3Qw
WTATBgcqhkjOPQIBBggqhkjOPQMBBwNCAAST2g6fmuC4nqhqgWSPW7HcOxzg6H7J
UsXp+vDHdDj5Fid9NlKaB+orfRq1eMrG2qy60LHzvhB/OFATIMZ2V2A4o0IwQDAP
BgNVHRMBAf8EBTADAQH/MA4GA1UdDwEB/wQEAwICBDAdBgNVHQ4EFgQUBfWtYlSo
aJsuJQifoCPoQdVHowgwCgYIKoZIzj0EAwIDSQAwRgIhALhQTp4MQdo1XERNldzT
bOx2uv1ek2fGL+qaAysSEYwYAiEA2wHP9ZJlt7oMXgTbzsBTGMXoXcDJwbKBQh3j
2+tlX/E=
-----END CERTIFICATE-----
"""


class Served(http.server.BaseHTTPRequestHandler):
    bodies: ClassVar[list[bytes]] = []

    def do_POST(self) -> None:
        Served.bodies.append(self.rfile.read(int(self.headers["Content-Length"])))
        if self.path == "/drop":
            self.wfile.write(b"HTTP/1.1 2")
        else:
            self.send_response(204 if self.path == "/ok" else 503)
            self.end_headers()


SERVER = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Served)
threading.Thread(target=SERVER.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{SERVER.server_address[1]}"


def posted(path: str) -> tuple[Post, list[Event]]:
    sent = Post(f"{BASE}{path}", BODY)
    events: list[Event] = []
    run.post(sent, events.append)
    return sent, events


def test_the_body_reaches_the_address_and_its_status_comes_back() -> None:
    sent, events = posted("/ok")
    assert events == [Posted(sent, 204)]
    assert Served.bodies[-1] == BODY


def test_a_proxy_set_on_the_pc_stays_out_of_the_scenarios(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    sent, events = posted("/ok")
    assert events == [Posted(sent, 204)]


def test_an_error_status_fails_with_the_status_and_the_post_that_failed() -> None:
    sent, events = posted("/busy")
    [failed] = events
    assert isinstance(failed, PostFailed) and failed.of is sent
    assert failed.reason == "HTTP Error 503: Service Unavailable"


def test_a_server_that_closes_halfway_through_its_reply_fails_as_the_network() -> None:
    sent, events = posted("/drop")
    reason = "HTTP/1.1 2"
    assert events == [PostFailed(sent, reason)]


def test_https_trusts_the_roots_of_the_pc_and_those_certifi_brings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "cacert.pem"
    bundle.write_text(PLANTED_ROOT, "ascii")
    monkeypatch.setattr(certifi, "where", lambda: str(bundle))
    pc = ssl.create_default_context().get_ca_certs(binary_form=True)
    held = run.tls().get_ca_certs(binary_form=True)
    assert set(held) == {*pc, ssl.PEM_cert_to_DER_cert(PLANTED_ROOT)}
