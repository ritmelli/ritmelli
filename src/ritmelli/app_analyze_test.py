import json
from pathlib import Path
from queue import SimpleQueue

import pytest

import ritmelli
from ritmelli.ports.process.child import app_argv, open_child

WAIT_S = 15


@pytest.mark.timeout(2 * WAIT_S)
def test_without_ffmpeg_the_child_writes_one_error_line_and_exits_with_0(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    request = {
        "stream": str(tmp_path / "one.flac"),
        "ffmpeg": str(tmp_path / "ffmpeg.exe"),
        "downbeat": None,
    }
    lines = SimpleQueue[str]()
    started = open_child(
        app_argv("--analyze"), lambda line: lines.put(line or ""), print, None
    )
    started.send(json.dumps(request))
    started.close()
    code = started.wait(WAIT_S)
    started.kill()
    answers = [json.loads(line) for line in iter(lambda: lines.get(timeout=WAIT_S), "")]
    errors = [answer["error"].split(":")[0] for answer in answers]
    assert (code, errors) == (0, ["FileNotFoundError"])
