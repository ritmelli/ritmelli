import gc
import sys
import threading
import time
from collections import Counter, deque
from importlib import import_module
from inspect import currentframe
from traceback import walk_stack
from typing import Any

from pytest import MonkeyPatch

from ritmelli.audio.ring import target_of
from ritmelli.ports.win_volume.mic_mute_test import FIRST, Mic, plugged
from ritmelli.ports.win_volume.run import MicMute

ROUNDS = 500
ENDED = ["UnregisterControlChangeNotify", "Release"]
pc = plugged(MonkeyPatch())
wrong: list[str] = []


def check(what: str, holds: bool) -> None:
    print(f"[{'PASS' if holds else 'FAIL'}] {what}", flush=True)
    wrong.extend([] if holds else [what])


def lookups_while_another_thread_samples_every_stack() -> None:
    wrapper = import_module("comtypes._post_coinit.unknwn")._compointer_base
    sample = import_module("ritmelli.diagnostics.stall")._threads
    mic, owner = pc.plug(FIRST, "USB"), [0]
    dropped, called = Counter[tuple[str, str]](), Counter[tuple[str, str]]()
    delete = wrapper.__del__

    def thread() -> str:
        return "owner" if threading.get_ident() == owner[0] else "sampler"

    def deleted(self: Any, *_: Any) -> None:
        if self:
            dropped[type(self).__name__, thread()] += 1
        delete(self)

    def looks() -> None:
        owner[0], mute = threading.get_ident(), MicMute()
        for _ in range(ROUNDS):
            read = mute.of(target_of(FIRST))
            mic.meanwhile.append(lambda: time.sleep(0))
            assert read is not None and read() is False

    mic.log = lambda method: called.update([(method, thread())])
    wrapper.__del__ = deleted
    worker = threading.Thread(target=looks)
    worker.start()
    while worker.is_alive():
        sample(None)
    worker.join()
    gc.collect()
    wrapper.__del__ = delete
    volume = {who: n for (name, who), n in dropped.items() if name == "POINTER(IAudioEndpointVolume)"}
    others = {name: n for (name, who), n in dropped.items() if who == "sampler"}
    registered, ended = (called[name, "owner"] for name in ("RegisterControlChangeNotify", ENDED[0]))
    print(f"{registered} registered and {ended} ended by the owner; volume pointers left to Python: {volume}")
    print(f"pointers of the lookup, not of the volume, that the sampler released: {others}")
    check("each listener is taken out by its own thread", registered == ended == ROUNDS)
    check("no pointer of the volume is left to another thread", not volume and pc.alive() == 0)
    pc.mics.clear()


class Collects(deque[int]):
    def append(self, state: int) -> None:
        super().append(state)
        gc.collect()


def a_read_collected_inside_a_notification() -> None:
    mic, ready, go = pc.plug(FIRST, "USB"), threading.Event(), threading.Event()

    def looks() -> None:
        cycle: list[Any] = [MicMute().of(target_of(FIRST))]
        cycle[0].__self__._notifications.states = Collects()
        cycle.append(cycle)
        cycle[0]()
        del cycle
        ready.set()
        go.wait()

    worker = threading.Thread(target=looks)
    worker.start()
    ready.wait()
    before, inside = len(mic.called), list[bool]()

    def collects(phase: str, _info: Any) -> None:
        if phase == "stop":
            running = [frame.f_code.co_name for frame, _ in walk_stack(currentframe())]
            inside.append("OnNotify" in running)

    gc.callbacks.append(collects)
    for _ in range(100):
        mic.tell(True, False)
    gc.callbacks.clear()
    print(f"{len(inside)} collections, {sum(inside)} inside a notification; calls meanwhile: {mic.called[before:]}")
    check("a collection inside a notification calls nothing", any(inside) and mic.called[before:] == [])
    go.set()
    worker.join()
    check("the end of the thread ends it once, in it", mic.called[before:] == ENDED and mic.threads == {worker.ident})
    check("nothing is left", pc.alive() == 0)
    pc.mics.clear()


def answers(mic: Mic, *steps: Any) -> list[bool | None]:
    """Each step is what comes before a read: the notifications, and then the mute itself."""
    read = MicMute().of(target_of(FIRST))
    assert read is not None
    told = list[bool | None]()
    for state, notifications in steps:
        mic.tell(*notifications)
        mic.muted = state
        told.append(read())
    return told


def notifications_that_come_late() -> None:
    mic = pc.plug(FIRST, "USB")
    long = answers(mic, (True, []), (True, [True]), (False, []), (False, [False]), (False, []))
    print(f"a mute of two reads, its notifications each one read late: {long}")
    check("it is told while it lasts, and not again", long == [True, True, False, False, False])
    short = answers(mic, (True, []), (False, []), (False, [True, False]), (False, []))
    print(f"a mute of one read, both notifications after the next one: {short}")
    check("it is told once more, and then no more", short == [True, False, True, False])
    older = answers(mic, (True, [False]), (False, [True, False]), (False, []))
    print(f"a mute of one read, which also takes an older notification that says not muted: {older}")
    check("it is told once more, and then no more", older == [True, True, False])


lookups_while_another_thread_samples_every_stack()
a_read_collected_inside_a_notification()
notifications_that_come_late()
sys.exit(bool(wrong))
