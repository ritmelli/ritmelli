import hashlib
import json
import re
import runpy
import sys
import time
import urllib.request
from codecs import BOM_UTF8
from email.message import Message
from http.client import IncompleteRead
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest
import voices

from ritmelli.ports.voice_changer import voice_manifest
from ritmelli.ports.voice_changer.voice_manifest import (
    File,
    Release,
    Voice,
    VoiceManifest,
)

FIRST = b"# Voices License\r\n\r\n**You** may use the voices.\r\n"
SECOND = b"## Another License #2\n"
FIRST_SHA = hashlib.sha256(FIRST).hexdigest()
SECOND_SHA = hashlib.sha256(SECOND).hexdigest()
ENGINE_SHA = "e" * 64
VOZ_SHA = "f" * 64
RELEASES = "https://github.com/owner/voices/releases/download"


def voice(name: str, text: bytes | None) -> Voice:
    files = [File("voz.json", 100_000, VOZ_SHA)]
    if text is not None:
        files.append(File("LICENSE.md", 150_000, hashlib.sha256(text).hexdigest()))
    return Voice(name, Release(f"{name}-v1", tuple(files)))


def manifest(*each: Voice) -> VoiceManifest:
    engine = Release("engine-v1", (File("content.onnx", 1_000_000, ENGINE_SHA),))
    return VoiceManifest("owner/voices", engine, each)


TWO = manifest(voice("deep", FIRST), voice("high", SECOND))
COPY = "Flags: external ignoreversion; Check: VoiceMissing"
LISTED = f"""#define VoicesMB "2"
#define VoicesUrl "{RELEASES}"
#define VoicesList \\
  "engine-v1|content.onnx|{ENGINE_SHA};" + \\
  "deep-v1|voz.json|{VOZ_SHA};" + \\
  "deep-v1|LICENSE.md|{FIRST_SHA};" + \\
  "high-v1|voz.json|{VOZ_SHA};" + \\
  "high-v1|LICENSE.md|{SECOND_SHA};" + \\
  ""

[Files]
Source: "{{tmp}}\\voices-engine-v1-content.onnx"; DestName: "content.onnx"; DestDir: "{{app}}\\vozes\\engine-v1"; ExternalSize: 1000000; {COPY}('engine-v1\\content.onnx', '{ENGINE_SHA}')
Source: "{{tmp}}\\voices-deep-v1-voz.json"; DestName: "voz.json"; DestDir: "{{app}}\\vozes\\deep-v1"; ExternalSize: 100000; {COPY}('deep-v1\\voz.json', '{VOZ_SHA}')
Source: "{{tmp}}\\voices-deep-v1-LICENSE.md"; DestName: "LICENSE.md"; DestDir: "{{app}}\\vozes\\deep-v1"; ExternalSize: 150000; {COPY}('deep-v1\\LICENSE.md', '{FIRST_SHA}')
Source: "{{tmp}}\\voices-high-v1-voz.json"; DestName: "voz.json"; DestDir: "{{app}}\\vozes\\high-v1"; ExternalSize: 100000; {COPY}('high-v1\\voz.json', '{VOZ_SHA}')
Source: "{{tmp}}\\voices-high-v1-LICENSE.md"; DestName: "LICENSE.md"; DestDir: "{{app}}\\vozes\\high-v1"; ExternalSize: 150000; {COPY}('high-v1\\LICENSE.md', '{SECOND_SHA}')
"""


def test_a_size_written_as_text_stops() -> None:
    engine = {"name": "content.onnx", "size": "1000000", "sha256": ENGINE_SHA}
    text = json.dumps(
        {
            "repo": "owner/voices",
            "voice_engine": {"tag": "engine-v1", "files": [engine]},
            "voices": [],
        }
    )
    stop = "the size of content.onnx in the voice manifest is not a whole number"
    with pytest.raises(SystemExit, match=stop):
        voices.voices_iss(voice_manifest.parse(text))


def test_a_license_with_a_byte_other_than_its_sha256_stops() -> None:
    changed = FIRST.replace(b".", b"!")
    stop = "the LICENSE.md of voice 1 does not match its sha256"
    with pytest.raises(SystemExit, match=stop):
        voices.licenses(manifest(voice("deep", FIRST)), lambda url: changed)


def test_a_license_two_voices_share_is_fetched_and_written_once() -> None:
    served = {f"{RELEASES}/deep-v1/LICENSE.md": FIRST}
    asked: list[str] = []

    def fetch(url: str) -> bytes:
        asked.append(url)
        return served[url]

    shared = manifest(voice("deep", FIRST), voice("high", FIRST))
    found = voices.licenses(shared, fetch)
    assert found == {FIRST_SHA: "Voices License\n\nYou may use the voices."}
    assert asked == [*served]


def test_a_download_that_may_pass_on_its_own_is_tried_three_times_and_a_404_once(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def refused(code: int) -> HTTPError:
        return HTTPError("", code, "", Message(), None)

    def tried(*answers: Exception | bytes) -> tuple[object, list[object]]:
        left, seen = [*answers], list[object]()

        def urlopen(url: str, timeout: float) -> BytesIO:
            seen.append((url, timeout))
            given = left.pop(0)
            if isinstance(given, Exception):
                raise given
            return BytesIO(given)

        monkeypatch.setattr(urllib.request, "urlopen", urlopen)
        monkeypatch.setattr(time, "sleep", seen.append)
        try:
            return voices.fetched("license"), seen
        except HTTPError as error:
            return error.code, seen

    baixa = Path(voices.__file__).with_name("msys2.ps1").read_text("utf-8")
    [waits] = re.findall(r"^\$WAITS = (\d+), (\d+)$", baixa, re.MULTILINE)
    [silent] = re.findall(r"^\$ANSWER = (\d+)$", baixa, re.MULTILINE)
    ask = ("license", int(silent))
    three = [ask, int(waits[0]), ask, int(waits[1]), ask]
    assert tried(refused(503), refused(429), FIRST) == (FIRST, three)
    assert capsys.readouterr().out.count("Trying again in") == 2
    assert tried(URLError("late"), TimeoutError(), FIRST) == (FIRST, three)
    assert tried(IncompleteRead(b""), refused(500), refused(500), FIRST) == (500, three)
    assert tried(refused(404), FIRST) == (404, [ask])


def test_a_voice_without_its_license_stops() -> None:
    stop = "voice 2 of the voice manifest has no LICENSE.md"
    with pytest.raises(SystemExit, match=stop):
        voices.licenses(
            manifest(voice("deep", FIRST), voice("high", None)), lambda url: FIRST
        )


def test_run_as_a_script_it_writes_the_list_and_the_license_in_the_folder_given(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    served = {f"{RELEASES}/deep-v1/LICENSE.md": FIRST}
    served[f"{RELEASES}/high-v1/LICENSE.md"] = SECOND

    def urlopen(url: str, timeout: float) -> BytesIO:
        return BytesIO(served[url])

    monkeypatch.setattr(voice_manifest, "shipped", lambda: TWO)
    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(sys, "argv", ["voices.py", str(tmp_path)])
    runpy.run_path(voices.__file__, run_name="__main__")
    listed, written = tmp_path / "voices.iss", tmp_path / "voices-license.txt"
    assert [listed.read_bytes()[:3], written.read_bytes()[:3]] == [BOM_UTF8] * 2
    assert listed.read_text("utf-8-sig") == LISTED
    assert written.read_text("utf-8-sig") == (
        "Voices License\n\nYou may use the voices.\n\nAnother License #2"
    )
    said = "the license of the voices has the sha256 of the manifest"
    assert capsys.readouterr().out == f"{said}, {FIRST_SHA}\n{said}, {SECOND_SHA}\n"
