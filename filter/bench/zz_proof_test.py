import shutil
import subprocess
import time
from contextlib import closing
from contextvars import ContextVar
from functools import cache
from pathlib import Path

import bench
import pytest
import session_voice_test as scenarios
import voice_area_test
from filter_test import ANOTHER, MICROPHONE
from raw_voice_open_test import ANYONE, read_only
from session_voice_area_test import access, any_maker, layout, name, now, on_a_test_ring, opened, session, text  # noqa: F401
from voice_area_test import fresh  # noqa: F401

from ritmelli.audio import ring
from ritmelli.audio.messages import CutVoice
from ritmelli.audio.raw_voice import area_test, gate
from ritmelli.audio.raw_voice.area import Area
from ritmelli.audio.raw_voice.area_test import area_text  # noqa: F401
from ritmelli.audio.raw_voice.area_test import bench as unit  # noqa: F401
from ritmelli.ports.raw_mic.run import AreaOrRing

FILTER = Path(__file__).parents[1]
LEAK = r"^assert \d+ == 0"
READ = "        const uint32_t permission = static_cast<const volatile uint32_t&>(a->pista_reservado);\n"
FREES = "        if (permission == 0) {\n"
PLANTS = {
    "writes in a mute": [(FREES, "        if (false) {\n")],
    "permission read after the voice": [(READ, ""), (FREES, READ + FREES)],
}


def built(apo):
    shell = "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"
    line = [*shell, FILTER / "bench/build.ps1", "-Apo", apo]
    done = subprocess.run(line, capture_output=True, text=True, errors="replace", timeout=100)
    assert done.returncode == 0, done.stdout + done.stderr
    return apo.parent / "bench/out/bench.dll"


def filter_that(plant, apo):
    shutil.copytree(FILTER / "apo", apo, ignore=shutil.ignore_patterns("saida"))
    source = (apo / "micfx.cpp").read_bytes().decode("utf-8").replace("\r\n", "\n")
    for old, new in PLANTS[plant]:
        assert source.count(old) == 1
        source = source.replace(old, new)
    (apo / "micfx.cpp").write_bytes(source.encode("utf-8"))
    return built(apo)


@pytest.fixture(scope="module")
def build(tmp_path_factory):
    return cache(lambda plant: filter_that(plant, tmp_path_factory.mktemp("planted") / "apo"))


@pytest.fixture
def shared(on_a_test_ring, access, any_maker, fresh):
    """The one of voice_area_test.py, without the area and the program that `opened` brings here."""
    microphones = MICROPHONE, MICROPHONE, ANOTHER
    ring, *copies = on_a_test_ring(*microphones, access=f"O:SY{access}{ANYONE}")
    with closing(read_only(copies[0].area, fresh.nbytes)) as read:
        yield ring, tuple(copies), read.memory.view(fresh.dtype)


@pytest.fixture
def plant(monkeypatch, build, half):
    """BUILT is one per context, and the programs run in threads of their own, so a planted build is its default."""
    for each in half:
        if each in PLANTS:
            monkeypatch.setattr(bench, "BUILT", ContextVar("BUILT", default=build(each)))
        else:
            each(monkeypatch)


def open_with_a_permission_of_0(monkeypatch):
    """In the gate: only the filter and the ring still know of the mute."""
    refusal = gate.refusal
    monkeypatch.setattr(gate, "refusal", lambda look, *rest: refusal(look._replace(permission=look.permission or 1), *rest))


def same_permission_after_a_switch(monkeypatch):
    """In the app: a new microphone goes on with the permission of the one before."""
    share = ring.Lap._share
    monkeypatch.setattr(ring.Lap, "_share", lambda lap, on, target: share(lap, on, int(target > 0)))


def same_origin_after_a_switch(monkeypatch):
    """In RawMic: the gate and the mute of Windows see one microphone and one copy of the filter."""
    look = AreaOrRing.raw_voice
    monkeypatch.setattr(AreaOrRing, "raw_voice", lambda voice: look(voice)._replace(target=1, source=()))


def block_of_before(monkeypatch):
    """In the area: a block counts whatever its permission and its microphone."""
    block = Area._block

    def relabelled(area, count):
        now = {"permission": area._ring.voice_permission(), "microphone": int(area._ring._target[0])}
        return block(area, count)._replace(**now)

    monkeypatch.setattr(Area, "_block", relabelled)


def no_beat_of_the_app(monkeypatch):
    """In the area: the app never looks stalled."""
    look = Area.raw_voice
    monkeypatch.setattr(Area, "raw_voice", lambda area: look(area)._replace(app_ms=0))


def no_discard(monkeypatch):
    monkeypatch.setattr(gate, "RAW_DISCARD_S", 0.0)


def three_mutes(session):
    session.open(MICROPHONE, 0.09)
    session.share()
    scenarios.mutes(session, 3)
    session.proves()


IN_A_MUTE = "writes in a mute", open_with_a_permission_of_0
SWITCH = same_permission_after_a_switch, same_origin_after_a_switch
UNDONE = scenarios.test_a_mute_or_a_stop_undone_before_the_next_lap_lets_nothing_of_it_out
SWITCHED = scenarios.test_after_a_switch_only_the_voice_of_the_new_microphone_leaves
STILL = scenarios.test_a_mute_given_while_the_sound_thread_stands_still_lets_nothing_out


def mute_between_two_looks(session, ring, area):
    """RawMic looks, a block comes, and a mute is undone in 1 ms. RawMic looks again once the new permission is there:
    it finds a block of before, and the one after that look has what was said in the mute."""
    raw = session.raw
    with raw._lock:
        raw._pass_on(time.perf_counter())
        came, before = int(area["written"][0]), ring.voice_permission()
        while area["written"][0] == came:
            time.sleep(0)
        session.forbid(CutVoice(True))
        until = time.perf_counter() + 0.001
        while time.perf_counter() < until:
            pass
        session.permit(CutVoice(False))
        while ring.voice_permission() in (0, before):
            time.sleep(0)
        raw._pass_on(time.perf_counter())


def said(half):
    return " + ".join(each if isinstance(each, str) else each.__name__.replace("_", " ") for each in half)


@pytest.mark.timeout(150)
@pytest.mark.parametrize(
    ("half", "scenario"),
    [
        (IN_A_MUTE, three_mutes),
        (SWITCH, SWITCHED),
        ((no_beat_of_the_app,), STILL),
        ((no_discard,), SWITCHED),
    ],
)
def test_the_plant_lets_a_voice_out(plant, session, half, scenario):
    with pytest.raises(AssertionError, match=LEAK) as leaked:
        scenario(session)
    print(f"\nLEAKS {said(half)}:", str(leaked.value).splitlines()[0])


@pytest.mark.timeout(150)
@pytest.mark.parametrize(
    ("half", "scenario"),
    [
        (IN_A_MUTE[:1], three_mutes),
        (IN_A_MUTE[1:], three_mutes),
        (SWITCH[:1], SWITCHED),
        (SWITCH[1:], SWITCHED),
        (("permission read after the voice",), UNDONE),
        ((block_of_before,), UNDONE),
        ((block_of_before,), SWITCHED),
    ],
)
def test_another_guard_covers_the_plant(plant, session, half, scenario):
    scenario(session)
    print(f"\nHOLDS {said(half)}: {session.heard()[1]} frames that may not leave")


@pytest.mark.timeout(150)
@pytest.mark.parametrize(
    ("half", "leaks"),
    [
        ((no_discard,), False),
        (("permission read after the voice", no_discard), False),
        ((block_of_before, no_discard), True),
    ],
)
def test_with_no_discard_only_the_block_of_before_lets_a_mute_out(plant, opened, session, name, fresh, half, leaks):
    session.open(MICROPHONE)
    session.share()
    session.talk()
    [ring], leaked = opened(), 0
    with closing(read_only(f"{name}Area", fresh.nbytes)) as read:
        for _ in range(20):
            before = session.heard()[1]
            mute_between_two_looks(session, ring, read.memory.view(fresh.dtype))
            session.talk()
            leaked += session.heard()[1] > before
    print(f"\nCOUNTS {said(half)}: {leaked} of 20 mutes let a voice out")
    assert (leaked > 5) is leaks


@pytest.mark.timeout(150)
@pytest.mark.parametrize("half", [("permission read after the voice",)])
def test_the_scenario_of_the_filter_catches_the_late_read(plant, half, shared, layout):
    with pytest.raises(AssertionError, match=r"^assert .*11.* == \(1 \+ 20\)") as caught:
        voice_area_test.test_a_copy_in_its_wait_beats_and_frees_the_area_once_the_wait_is_over(shared, layout)
    print(f"\nCAUGHT {said(half)}:", str(caught.value).splitlines()[0])


@pytest.mark.timeout(60)
@pytest.mark.parametrize("half", [(block_of_before,)])
def test_the_test_beside_the_code_catches_the_block_of_before(plant, half, unit, monkeypatch):
    for each in ("CI", "BUILD_NUMBER"):  # with either, pytest writes the whole diff of 2,000 samples, past any time limit
        monkeypatch.delenv(each, raising=False)
    with pytest.raises(AssertionError, match=r"^assert \(\w+, 16000.* == \(True, 44100") as caught:
        area_test.test_a_block_of_another_permission_or_microphone_stays_out(unit)
    print(f"\nCAUGHT {said(half)}:", str(caught.value).splitlines()[0][:120])
