import sys
import threading
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from inspect import currentframe
from pathlib import Path
from traceback import walk_stack
from types import FrameType

import pytest

import ritmelli
from ritmelli.audio.ring import target_of
from ritmelli.ports.process.run import run
from ritmelli.ports.win_volume.mic_mute_test import FIRST, NOWHERE, SECOND, Mic, Pc
from ritmelli.ports.win_volume.mic_mute_test import pc as pc
from ritmelli.ports.win_volume.run import MicMute

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")

LISTENS = ["Activate", "RegisterControlChangeNotify"]
STOPS = ["UnregisterControlChangeNotify", "Release"]
EXIT = """
import os, threading
from pytest import MonkeyPatch
from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume.mic_mute_test import FIRST, plugged
from ritmelli.ports.win_volume.run import MicMute
mic, listening = plugged(MonkeyPatch()).plug(FIRST, "USB"), threading.Event()
def reads():
    print(MicMute().of(target_of(FIRST))(), flush=True)
def reads_on():
    reads()
    listening.set()
    threading.Event().wait()
threading.Thread(target=reads_on, daemon=True).start()
listening.wait()
reads()
mic.log = lambda method: os.write(1, method.encode())
"""


def reads_once(
    mic: Mic,
    kept: list[Callable[[], bool | None]],
    sampled: list[tuple[FrameType, int]],
    fails: bool,
) -> None:
    read = MicMute().of(target_of(FIRST))
    assert read is not None
    kept.append(read)
    mic.meanwhile.append(lambda: sampled.extend(walk_stack(currentframe())))
    assert read() is False
    if fails:
        raise LookupError


def test_a_mute_undone_between_two_reads_is_told_once(pc: Pc) -> None:
    mic = pc.plug(FIRST, "USB")
    read = MicMute().of(target_of(FIRST))
    assert read is not None
    for changes in ([True, False], [True, False, True, False]):
        mic.tell(*changes)
        assert [read(), read()] == [True, False]
    mic.tell(False)
    assert read() is False
    mic.tell(True, False)
    with ThreadPoolExecutor(1) as other:
        assert other.submit(read).result() is None
    mic.unplugged = True
    assert read() is None
    mic.unplugged = False
    assert [read(), read()] == [True, False]
    assert MicMute().of(target_of(NOWHERE)) is None


def test_a_change_during_a_read_is_told_once_and_hides_no_later_mute(pc: Pc) -> None:
    mic, mute = pc.plug(FIRST, "USB"), MicMute()
    changes: list[tuple[bool, list[bool], list[bool], bool]] = [
        (True, [False], [], False),
        (True, [False], [True, False], True),
        (True, [], [False, True, False], True),
        (True, [True], [False], False),
        (True, [], [True, False], False),
        (False, [True], [True, False], False),
        (False, [True, False], [True, False], True),
    ]
    for mic.muted, during, after, again in changes:
        read = mute.of(target_of(FIRST))
        assert read is not None
        mic.meanwhile.append(partial(mic.tell, *during))
        told = [read()]
        for later in (after, [], [True, False], []):
            mic.tell(*later)
            told.append(read())
        assert told == [True, again, False, True, False]
    assert mute.of(target_of(NOWHERE)) is None


def test_the_next_lookup_ends_the_one_before_it(pc: Pc) -> None:
    first, second, mute = pc.plug(FIRST, "USB"), pc.plug(SECOND, "USB"), MicMute()
    for left in (False, True):
        first.unplugged = False
        old = mute.of(target_of(FIRST))
        first.unplugged = left
        new = mute.of(target_of(SECOND))
        assert old is not None
        assert new is not None
        second.tell(True, False)
        assert (old(), new(), new()) == (None, True, False)
        assert mute.of(target_of(NOWHERE)) is None
        assert (new(), pc.alive()) == (None, 0)
    assert first.called == [*LISTENS, *STOPS] * 2


def test_a_thread_that_ends_stops_listening_also_with_its_stack_sampled(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    raised = list[type[BaseException]]()

    def ended_by(error: threading.ExceptHookArgs) -> None:
        raised.append(error.exc_type)

    monkeypatch.setattr(threading, "excepthook", ended_by)
    for fails in (False, True):
        mic, kept = pc.plug(FIRST, "USB"), list[Callable[[], bool | None]]()
        sampled = list[tuple[FrameType, int]]()
        thread = threading.Thread(target=reads_once, args=(mic, kept, sampled, fails))
        thread.start()
        thread.join()
        assert raised == [LookupError] * fails
        assert "read" in {frame.f_code.co_name for frame, _ in sampled}
        assert (mic.listeners, pc.alive(), kept[0]()) == ([], 0, None)
        sampled.clear()
        assert mic.called == [*LISTENS, "GetMute", *STOPS]
        assert mic.threads == {thread.ident}
        pc.mics.clear()


def test_a_microphone_windows_does_not_tell_about_has_no_read(pc: Pc) -> None:
    mic, mute = pc.plug(FIRST, "USB"), MicMute()
    mic.meanwhile.append(partial(setattr, mic, "unplugged", True))
    assert mute.of(target_of(FIRST)) is None
    assert (mic.called, pc.alive()) == ([*LISTENS, "Release"], 0)
    mic.unplugged = False
    assert mute.of(target_of(FIRST)) is not None
    assert mute.of(target_of(NOWHERE)) is None


@pytest.mark.timeout(35)
def test_the_exit_of_python_calls_no_microphone_it_still_listens_to(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("PYTHONPATH", str(Path(ritmelli.__file__).parents[1]))
    assert run([sys.executable, "-c", EXIT], 30) == (0, "False\n" * 2)
