import gc
import sys
import threading
from typing import Any

import pytest

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume import mic_mute_test as fake
from ritmelli.ports.win_volume import run
from ritmelli.ports.win_volume.mic_mute_test import FIRST, REGISTER, SECOND, UNREGISTER

pc = fake.pc
pytestmark = fake.pytestmark
LOOKED_UP = ["Activate", REGISTER]
FINISHED = [*LOOKED_UP, "GetMute", UNREGISTER]
LOOKUP = ("finalize.__init__", "from_param", "QueryInterface", "_Registration.__init__")


def test_a_mute_undone_between_two_reads_is_read_once(pc: fake.Pc) -> None:
    class Snapshot(tuple[Any, ...]):
        def __gt__(self, other: tuple[Any, ...], /) -> bool:
            mic.mute(True, False)
            return super().__gt__(other)

    other, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "BTHENUM")
    assert (read := run.MicMute().of(target_of(FIRST))) is not None
    listener = run.core_audio().MuteNotifications
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(listener, "state", Snapshot(listener.state))
        assert (read(), read(), read()) == (False, True, False)
    mic.mute(True, False, True, False)
    assert (read(), read()) == (True, False)
    other.meanwhile = [True, False]
    assert (told := run.MicMute().of(target_of(SECOND))) is not None
    assert (told(), read()) == (True, False)
    mic.meanwhile = [True, False]
    late, answers = run.MicMute().of(target_of(FIRST)), list[bool | None]()
    assert late is not None
    fake.in_a_thread(lambda: answers.append(late()))
    for fails, on in [("GetMute", False), ("", False), ("", True), ("GetMute", True)]:
        mic.failing, mic.muted = fails, on
        answers.append(late())
    assert answers == [None, None, True, True, None]
    mic.mute(True, False)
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
    def defer(*write: Any) -> None:
        held.append(write)

    other, mic = pc.plug(SECOND, "USB"), pc.plug(FIRST, "HDAUDIO")
    listener, held = run.core_audio().MuteNotifications, list[Any]()
    assert (read := run.MicMute().of(target_of(FIRST))) is not None
    for delayed_unmute in (False, True):
        mic.mute(delayed_unmute, level=0.5 if delayed_unmute else 0.75)
        if delayed_unmute:
            assert read() is True
            mic.muted = False
        assert read() is False
        mic.muted = other.muted = True
        assert read() is True
        mic.mute(False, True, False)
        assert read() is False
        mic.mute(True)
        assert (read(), read()) == (True, True)
        mic.muted = False
        if delayed_unmute:
            assert read() is False
        mic.mute(True, False, level=0.75)
        assert read() is False
        mic.mute(True)
        assert (fresh := run.MicMute().of(target_of(SECOND))) is not None
        mic.meanwhile, other.meanwhile = [False], [False]
        assert read() is True
        with pytest.MonkeyPatch.context() as patch:
            if delayed_unmute:
                patch.setattr(listener, "__setattr__", defer)
            assert fresh() is True
        if delayed_unmute:
            setattr(*held.pop())
        assert fresh() is False
        mic.mute(True, False)
        other.mute(True, False)
        assert (read(), read()) == (True, False)
        assert (fresh(), fresh()) == (True, False)


def test_replacing_a_lookup(pc: fake.Pc, monkeypatch: pytest.MonkeyPatch) -> None:
    end = (api := run.core_audio().IAudioEndpointVolume).UnregisterControlChangeNotify

    def ended_with_an_error(endpoint: Any, listener: Any) -> None:
        if pc.alive() == 2:
            end(endpoint, listener)
        raise OSError

    first, second, mute = pc.plug(FIRST, "USB"), pc.plug(SECOND, "USB"), run.MicMute()
    first.muted = second.muted = True
    old = [mute.of(target_of(guid)) for guid in (SECOND, FIRST, FIRST)]
    assert [read() for read in old if read] == [None, None, True]
    first.mute(False, True, False)
    assert run.MicMute().of(target_of(SECOND)) is not None
    assert [read() for read in old if read] == [None, None, True]
    fake.in_a_thread(mute.of, target_of(SECOND))
    assert (len(first.listeners), second.listeners) == (1, [])
    first.unplugged = True
    old.append(mute.of(target_of(SECOND)))
    assert (first.listeners, first.called[-1]) == ([], UNREGISTER)
    assert [read() for read in old if read] == [None, None, None, True]
    monkeypatch.setattr(api, UNREGISTER, ended_with_an_error)
    assert mute.of(target_of(fake.NOWHERE)) is None
    assert (second.called[-1], pc.alive()) == (UNREGISTER, 0)
    old.append(mute.of(target_of(SECOND)))
    del mute
    assert [read() for read in old if read] == [None, None, None, None, True]
    del old[-1]
    assert (second.called[-1], pc.alive()) == (UNREGISTER, 0)
    for collect in (gc.collect, lambda: fake.in_a_thread(gc.collect)):
        second.threads.clear()
        leave_cycle()
        collect()
        if collect is not gc.collect:
            assert (second.called[-2:], pc.alive()) == (LOOKED_UP, 2)
            assert [read() for read in old if read] == [None] * 4
        assert (second.called[-3:], pc.alive()) == ([*LOOKED_UP, UNREGISTER], 0)
        assert second.threads == {threading.get_ident()}


def leave_cycle() -> None:
    cycle: list[Any] = [run.MicMute().of(target_of(SECOND))]
    cycle.append(cycle)


@pytest.mark.parametrize("fails", ["return", "raise", REGISTER])
def test_thread_exit(fails: str, pc: fake.Pc, monkeypatch: pytest.MonkeyPatch) -> None:
    second, first = pc.plug(SECOND, "USB"), pc.plug(FIRST, "USB")
    mute, kept, raised = run.MicMute(), list[Any](), list[threading.ExceptHookArgs]()
    listener, frames = run.core_audio().MuteNotifications, list[Any]()
    first.failing, told, released_by = fails, listener.OnNotify, set[int]()

    def told_as_the_collector_runs(mutes: Any, notification: Any) -> None:
        gc.collect()
        told(mutes, notification)

    def released(obj: Any) -> None:
        released_by.add(threading.get_ident())

    def work() -> None:
        sys.setprofile(lambda frame, event, arg: frames.append(frame))
        kept.append(mute.of(target_of(FIRST)))
        frames[:] = [f for f in frames[:] if f.f_code.co_qualname.endswith(LOOKUP)]
        frames[:] = [f for f in frames[:] if f.f_back.f_globals is vars(run)]
        if kept[0] is not None:
            kept.append(kept[0]())
            sys.setprofile(None)
            leave_cycle()
            second.meanwhile = [True]
            for _ in range(2):
                unread: list[Any] = [run.MicMute()]
                unread.append(unread[0].of(target_of(SECOND)))
                fake.in_a_thread(unread.clear)
                kept.append((list(second.called), pc.alive()))
        if fails == "raise":
            raise LookupError

    monkeypatch.setattr(threading, "excepthook", raised.append)
    monkeypatch.setattr(listener, "OnNotify", told_as_the_collector_runs)
    monkeypatch.setattr("comtypes.COMObject._final_release_", released)
    ended = fake.in_a_thread(work)
    assert (first.listeners, pc.alive()) == ([], 0)
    assert released_by == first.threads == {ended}
    frames.clear()
    assert [each.exc_type for each in raised] == [LookupError] * (fails == "raise")
    if fails == REGISTER:
        assert (kept, first.called) == ([None], LOOKED_UP)
        return
    assert (kept[0](), kept[1], first.called) == (None, False, FINISHED)
    answered = [*LOOKED_UP * 2, UNREGISTER, UNREGISTER, *LOOKED_UP]
    assert kept[2:] == [(LOOKED_UP * 2, 6), (answered, 4)]
    assert second.called == [*answered, UNREGISTER]
    assert (second.threads, second.held) == ({ended}, [6, 4, 4])
