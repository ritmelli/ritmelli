import gc
import sys
import threading
from functools import partial
from typing import Any

import pytest

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import mic_mute_test as fake
from ritmelli.ports.win_volume import run
from ritmelli.ports.win_volume.mic_mute_test import FIRST, REGISTER, SECOND, UNREGISTER
from ritmelli.ports.win_volume.mic_mute_test import pc as pc

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="Windows Core Audio")

LOOKED_UP = ["Activate", REGISTER]
IN_LOOKUP = ("finalize.__init__", "from_param", "QueryInterface")


def test_a_mute_undone_between_two_reads_is_read_once(pc: fake.Pc) -> None:
    _, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "BTHENUM")
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    for times in (1, 2):
        for _ in range(times):
            mic.mute(True, False)
        assert (read(), read()) == (True, False)
    mic.mute(True, False)
    unread = list[bool | None]()
    fake.in_a_thread(lambda: unread.append(read()))
    mic.failing = "GetMute"
    assert [*unread, read()] == [None, None]
    mic.failing = ""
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
            mic.mute(undone, False)
            answers.append(late())
        mic.failing = ""
        assert [*answers, late(), late()] == [None, None, True, False]
    assert mic.called == ["GetMute"] * 8


def test_a_change_of_volume_leaves_the_read_as_the_mute_is(pc: fake.Pc) -> None:
    other, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "HDAUDIO")
    other.muted = True
    read = run.MicMute().of(target_of(FIRST))
    assert read is not None
    fake.in_a_thread(mic.notify)
    assert read() is False
    mic.mute(True)
    assert read() is True
    mic.mute(False)
    assert read() is False


def test_a_new_lookup_ends_the_last_one_of_its_thread_also_when_windows_fails(
    pc: fake.Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    volume = run.core_audio().IAudioEndpointVolume
    end = volume.UnregisterControlChangeNotify

    def ended_with_an_error(endpoint: Any, listener: Any) -> None:
        if pc.alive() == 2:
            end(endpoint, listener)
        raise OSError

    first, second = pc.plug(FIRST, "USB"), pc.plug(SECOND, "USB")
    first.muted = second.muted = True
    mute = run.MicMute()
    old = [mute.of(target_of(guid)) for guid in (SECOND, FIRST, FIRST)]
    assert [read() for read in old if read] == [None, None, True]
    assert run.MicMute().of(target_of(SECOND)) is not None
    assert [read() for read in old if read] == [None, None, True]
    fake.in_a_thread(partial(mute.of, target_of(SECOND)))
    assert (len(first.listeners), second.listeners) == (1, [])
    first.unplugged = True
    old.append(mute.of(target_of(SECOND)))
    assert (first.listeners, first.called[-1]) == ([], UNREGISTER)
    assert [read() for read in old if read] == [None, None, None, True]
    monkeypatch.setattr(volume, UNREGISTER, ended_with_an_error)
    assert mute.of(target_of(fake.NOWHERE)) is None
    assert (second.called[-1], pc.alive()) == (UNREGISTER, 0)
    old.append(mute.of(target_of(SECOND)))
    del mute
    assert [read() for read in old if read] == [None, None, None, None, True]
    del old[-1]
    assert (second.called[-1], pc.alive()) == (UNREGISTER, 0)
    for collect in (gc.collect, partial(fake.in_a_thread, gc.collect)):
        second.threads.clear()
        cycle: list[Any] = [run.MicMute().of(target_of(SECOND))]
        cycle.append(cycle)
        del cycle
        collect()
        if collect is not gc.collect:
            assert (second.called[-2:], pc.alive()) == (LOOKED_UP, 2)
            assert [read() for read in old if read] == [None] * 4
        assert (second.called[-1], pc.alive()) == (UNREGISTER, 0), collect
        assert second.called[-3:] == [*LOOKED_UP, UNREGISTER]
        assert second.threads == {threading.get_ident()}


@pytest.mark.parametrize("fails", [False, True])
def test_a_thread_that_ends_has_ended_its_notifications(
    fails: bool, pc: fake.Pc, monkeypatch: pytest.MonkeyPatch
) -> None:
    mics = [pc.plug(guid, "USB") for guid in (SECOND, FIRST)]
    mute, kept, raised = run.MicMute(), list[Any](), list[threading.ExceptHookArgs]()
    listener, frames = run.core_audio().MuteNotifications, list[Any]()
    told, released_by = listener.OnNotify, set[int]()

    def told_as_the_collector_runs(mutes: Any, notification: Any) -> None:
        gc.collect()
        told(mutes, notification)

    def released(obj: Any) -> None:
        released_by.add(threading.get_ident())

    def work() -> None:
        sys.setprofile(lambda frame, event, arg: frames.append(frame))
        kept.append(mute.of(target_of(FIRST)))
        frames[:] = [
            f
            for f in frames[:]
            if f.f_code.co_qualname.endswith(IN_LOOKUP)
            and f.f_back.f_globals is vars(run)
        ]
        kept.append(kept[0]())
        sys.setprofile(None)
        cycle: list[Any] = [run.MicMute().of(target_of(SECOND))]
        cycle.append(cycle)
        del cycle
        mics[0].meanwhile = [True]
        for _ in range(2):
            unread: list[Any] = [run.MicMute()]
            unread.append(unread[0].of(target_of(SECOND)))
            fake.in_a_thread(unread.clear)
            kept.append((list(mics[0].called), pc.alive()))
        if fails:
            raise LookupError

    monkeypatch.setattr(threading, "excepthook", raised.append)
    monkeypatch.setattr(listener, "OnNotify", told_as_the_collector_runs)
    monkeypatch.setattr("comtypes.COMObject._final_release_", released)
    ended = fake.in_a_thread(work)
    assert (mics[1].listeners, pc.alive()) == ([], 0)
    assert released_by == {ended}
    frames.clear()
    assert mics[1].called == ["Activate", REGISTER, "GetMute", UNREGISTER]
    assert mics[1].threads == {ended}
    assert [type(each.exc_value) for each in raised] == [LookupError] * fails
    assert (kept[0](), kept[1], mics[1].called[-1]) == (None, False, UNREGISTER)
    answered = [*LOOKED_UP * 2, UNREGISTER, UNREGISTER, *LOOKED_UP]
    assert kept[2:] == [(LOOKED_UP * 2, 6), (answered, 4)]
    assert mics[0].called == [*answered, UNREGISTER]
    assert (mics[0].threads, mics[0].held) == ({ended}, [6, 4, 4])


def test_a_refused_registration_gives_no_read_and_ends_nothing(pc: fake.Pc) -> None:
    _, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "USB")
    mic.failing = REGISTER
    assert run.MicMute().of(target_of(FIRST)) is None
    assert (mic.called, pc.alive()) == (["Activate", REGISTER], 0)
