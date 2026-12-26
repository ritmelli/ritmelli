import gc
import sys
import threading
from functools import partial
from typing import Any

import pytest

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import run
from ritmelli.ports.win_volume.mic_mute_test import (
    FIRST,
    NOWHERE,
    REGISTER,
    SECOND,
    UNREGISTER,
    Pc,
    in_a_thread,
)
from ritmelli.ports.win_volume.mic_mute_test import pc as pc

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")


def test_a_mute_undone_between_two_reads_is_read_once(pc: Pc) -> None:
    pc.plug(SECOND, "USB")
    mic = pc.plug(FIRST, "BTHENUM")
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    for times in (1, 2):
        for _ in range(times):
            mic.mute(True)
            mic.mute(False)
        assert (read(), read()) == (True, False)
    mic.mute(True)
    mic.mute(False)
    unread = list[bool | None]()
    in_a_thread(lambda: unread.append(read()))
    mic.failing = "GetMute"
    unread.append(read())
    mic.failing = ""
    assert unread == [None, None]
    assert (read(), read()) == (True, False)
    mic.meanwhile = [True, False]
    assert (read(), read()) == (True, False)
    mic.meanwhile = [True, False]
    told = run.MicMute().of(target_of(FIRST))
    assert told is not None
    assert (told(), told()) == (True, False)
    mic.meanwhile = [True, False]
    late = run.MicMute().of(target_of(FIRST))
    assert late is not None
    answers = list[bool | None]()
    for fails, on in [("GetMute", False), ("", False), ("", True), ("GetMute", True)]:
        mic.failing, mic.muted = fails, on
        answers.append(late())
    assert answers == [None, True, True, None]
    mic.failing, mic.context, mic.meanwhile = "", range(0), [True, False]
    assert (late(), late()) == (True, False), "told with an empty context"
    mic.called.clear()
    for before in (True, False):
        mic.failing, answers = "GetMute", list[bool | None]()
        for undone in (before, not before):
            mic.mute(undone)
            mic.mute(False)
            answers.append(late())
        mic.failing = ""
        assert [*answers, late(), late()] == [None, None, True, False]
    assert mic.called == ["GetMute"] * 8


def test_a_change_of_volume_leaves_the_read_as_the_mute_is(pc: Pc) -> None:
    other, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "HDAUDIO")
    other.muted = True
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    in_a_thread(mic.notify)
    assert read() is False
    mic.mute(True)
    assert read() is True
    mic.mute(False)
    assert read() is False


def test_a_new_lookup_ends_the_last_one_of_its_thread_also_when_windows_fails(
    pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    volume = run.core_audio().IAudioEndpointVolume
    end = volume.UnregisterControlChangeNotify

    def ended_with_an_error(endpoint: Any, listener: Any) -> None:
        both_pointers_held = pc.alive() == 2
        if both_pointers_held:
            end(endpoint, listener)
        raise OSError

    first, second = pc.plug(FIRST, "USB"), pc.plug(SECOND, "USB")
    first.muted = second.muted = True
    mute = run.MicMute()
    old = [mute.of(target_of(guid)) for guid in (SECOND, FIRST, FIRST)]
    assert [read() for read in old if read] == [None, None, True]
    assert run.MicMute().of(target_of(SECOND)) is not None
    assert [read() for read in old if read] == [None, None, True]
    in_a_thread(partial(mute.of, target_of(SECOND)))
    assert (len(first.listeners), second.listeners) == (1, [])
    first.unplugged = True
    old.append(mute.of(target_of(SECOND)))
    assert (first.listeners, first.called[-1]) == ([], UNREGISTER)
    assert [read() for read in old if read] == [None, None, None, True]
    monkeypatch.setattr(volume, UNREGISTER, ended_with_an_error)
    assert mute.of(target_of(NOWHERE)) is None
    assert (second.called[-1], pc.alive()) == (UNREGISTER, 0)
    old.append(mute.of(target_of(SECOND)))
    del mute
    assert [read() for read in old if read] == [None, None, None, None, True]
    del old[-1]
    assert (second.called[-1], pc.alive()) == (UNREGISTER, 0)
    for collect in (gc.collect, partial(in_a_thread, gc.collect)):
        cycle: list[Any] = [run.MicMute().of(target_of(SECOND))]
        cycle.append(cycle)
        del cycle
        collect()
        assert (second.called[-1], pc.alive()) == (UNREGISTER, 0), collect


@pytest.mark.parametrize("fails", [False, True])
def test_a_thread_that_ends_has_ended_its_notifications(
    fails: bool, pc: Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    mics = [pc.plug(guid, "USB") for guid in (SECOND, FIRST)]
    mute, kept, raised = run.MicMute(), list[Any](), list[BaseException | None]()

    def hook(told: threading.ExceptHookArgs) -> None:
        raised.append(told.exc_value)

    def work() -> None:
        kept.append(mute.of(target_of(FIRST)))
        kept.append(kept[0]())
        if fails:
            raise LookupError

    monkeypatch.setattr(threading, "excepthook", hook)
    ended = in_a_thread(work)
    assert (mics[1].listeners, pc.alive()) == ([], 0)
    assert mics[1].called == ["Activate", REGISTER, "GetMute", UNREGISTER]
    assert mics[1].threads == {ended}
    assert [type(each) for each in raised] == [LookupError] * fails
    assert (kept[0](), kept[1], mics[1].called[-1]) == (None, False, UNREGISTER)


def test_a_registration_windows_refuses_gives_no_read_and_ends_nothing(pc: Pc) -> None:
    pc.plug(SECOND, "USB")
    mic = pc.plug(FIRST, "USB")
    mic.failing = REGISTER
    assert run.MicMute().of(target_of(FIRST)) is None
    assert (mic.called, pc.alive()) == (["Activate", REGISTER], 0)
