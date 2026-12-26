from io import BytesIO
from pathlib import Path
from threading import Event, current_thread
from unittest.mock import Mock

import pytest

from ritmelli.audio.growing import Growing
from ritmelli.audio.messages import RATE
from ritmelli.ports.ffmpeg import run
from ritmelli.ports.ffmpeg.run_test import FFMPEG
from ritmelli.ports.ffmpeg.tuning import FREEZE_S
from ritmelli.ports.process.child import Child


@pytest.mark.parametrize("end", ("finish", "cancel", "failure"))
def test_a_temporary_end_waits_for_the_writer_or_a_stop(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, end: str
) -> None:
    file = tmp_path / "audio.webm"
    file.write_bytes(b"first")
    stream = Growing(str(file))
    heard, closed = Event(), Event()
    background, ended_first = list[bool](), list[bool]()
    child = Mock(spec=Child)

    def written(_data: bytes) -> None:
        background.append(current_thread().daemon)
        heard.set()

    def killed() -> None:
        stream.notify()
        ended_first.append(closed.wait(0.1))

    child.write.side_effect = written
    child.kill.side_effect = killed
    child.close.side_effect = closed.set
    spawn = Mock(return_value=child)
    monkeypatch.setattr(run, "spawn", spawn)
    seconds = 2.75 / RATE if end == "finish" else 0.0
    reader = run.decoder(FFMPEG)(stream, seconds)
    try:
        args = spawn.call_args.args[0]
        source = ["-protocol_whitelist", "pipe", "-xerror", "-i", "pipe:0"]
        seek = (
            ["-af", f"aresample={RATE},atrim=start_sample=3"] if end == "finish" else []
        )
        assert args[args.index("error") + 1 : args.index("-f")] == source + seek
        assert heard.wait(1) and background == [True] and not closed.is_set()
        if end == "cancel":
            reader.close()
            assert closed.is_set()
        else:
            if end == "finish":
                with file.open("ab") as writer:
                    writer.write(b"second")
            stream.notify(end == "finish")
            assert closed.wait(1)
        sent = [call.args[0] for call in child.write.call_args_list]
        assert sent == ([b"first", b"second"] if end == "finish" else [b"first"])
        assert ended_first == ([] if end == "finish" else [False])
    finally:
        reader.close()


def test_a_complete_file_needs_no_writer(monkeypatch: pytest.MonkeyPatch) -> None:
    child = Mock(spec=Child)
    monkeypatch.setattr(run, "spawn", Mock(return_value=child))
    reader = run.decoder(FFMPEG)("audio.webm", 0.0)
    child.stdout = BytesIO(bytes(run.FRAME_BYTES))
    timer = Mock()
    monkeypatch.setattr(run.threading, "Timer", timer)
    assert reader.read(1) is not None
    timer.assert_not_called()
    reader.close()
    child.kill.assert_called_once_with()
    child.close.assert_not_called()


@pytest.mark.parametrize("remote", (True, False))
def test_only_the_first_read_waits_for_the_seek_with_a_deadline(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, remote: bool
) -> None:
    file = tmp_path / "part.webm"
    file.touch()
    timer, child = Mock(), Mock(spec=Child)
    monkeypatch.setattr(run.threading, "Timer", timer)
    monkeypatch.setattr(run, "spawn", Mock(return_value=child))

    def read(size: int) -> bytes:
        timer.return_value.start.assert_called_once_with()
        assert timer.return_value.cancel.call_count == count - 1
        return bytes(size)

    child.stdout = Mock()
    child.stdout.read.side_effect = read
    stream = "https://stream.invalid" if remote else Growing(str(file))
    reader = run.decoder(FFMPEG)(stream, 30.0)
    try:
        for count in (1, 2):
            block = reader.read(count)
            assert block is not None and len(block) == count
            timer.return_value.cancel.assert_called_once_with()
        timer.assert_called_once_with(FREEZE_S, child.kill, ["frozen"])
    finally:
        reader.close()
