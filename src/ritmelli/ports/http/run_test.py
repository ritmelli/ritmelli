import ssl
from pathlib import Path

import certifi
import pytest

from ritmelli.ports.http import run
from ritmelli.ports.http.effects import Got
from ritmelli.ports.http.get_test import BASE, answers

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


def test_a_proxy_set_on_the_pc_stays_out_of_the_scenarios(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    monkeypatch.setattr(run, "tls", lambda: context)
    monkeypatch.setenv("http_proxy", "http://127.0.0.1:9")
    monkeypatch.delenv("no_proxy", raising=False)
    monkeypatch.delenv("NO_PROXY", raising=False)
    sent, event = answers(f"{BASE}/ok")
    assert event == Got(sent, 204)


def test_https_trusts_the_roots_of_the_pc_and_those_certifi_brings(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bundle = tmp_path / "cacert.pem"
    bundle.write_text(PLANTED_ROOT, "ascii")
    monkeypatch.setattr(certifi, "where", lambda: str(bundle))
    pc = ssl.create_default_context().get_ca_certs(binary_form=True)
    held = run.tls().get_ca_certs(binary_form=True)
    assert set(held) == {*pc, ssl.PEM_cert_to_DER_cert(PLANTED_ROOT)}
