import re
import runpy
import shutil
import sys
from collections import Counter
from collections.abc import Callable
from functools import partial
from itertools import product
from pathlib import Path
from typing import Any
from unittest.mock import Mock, call

import compare
import numpy as np
import pytest
from bench import BUILT, Bench, clock, dll
from compare import ANOTHER, FIELDS, LAYOUT, MICROPHONE, difference, seen
from numpy.typing import NDArray

from ritmelli.audio.ring import target_of
from ritmelli.features.voice.ops.effects import effects

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")

Memory = NDArray[np.uint8]
Heard = tuple[list[Any], bool]
Spoil = Callable[[list[Any], bool, bool], Heard]


@pytest.fixture
def copied(tmp_path: Path) -> Path:
    """The same build in a file of its own, which Windows loads as another DLL."""
    return Path(shutil.copyfile(BUILT.get(), tmp_path / "bench.dll"))


def did(name: str, was: Any, now: Any, sound: Any) -> dict[str, Any]:
    """What the filter did in the block of that name, from the ring before and after it
    and from the sound that came out."""
    old, new, limits = was["ring"], now["ring"], LAYOUT.constants
    assert new["escrito"] == old["escrito"] or "music" in name
    before, after = old["leitor"], new["leitor"]
    mixed = ((before["dono"] == after["dono"]) & (before["lido"] < after["lido"])).any()
    read, reads = (
        ((ring["pista_lido"] >= 0) & (ring["leitor"]["dono"] > 0)).any()
        for ring in (old, new)
    )
    time, voice = after["batida"].max(), "silence" not in name
    late, stopped = time - new["batida_app"], time - new["pista_batida"]
    cut, heard, effect = voice and new["sem_voz"], sound.any(), name.split(", ")[4]
    picked, on = new["alvo"] == target_of(MICROPHONE), new["pista_ligada"]
    left, gap = picked and read and not reads, sound[0].any() and not sound[-1].any()
    asked = new["preset"][: new["preset_n"]].tobytes()
    assert asked == compare.preset(effect, int(name.split()[0]))
    return {
        effect: effect == "none" or new["fx_escrito"] > old["fx_escrito"],
        "takeover": was["owner"] and now["owner"] not in (0, was["owner"]),
        "silence mark": picked and now["silence mark"],
        "unpicked": cut and heard and new["alvo"] == target_of(ANOTHER),
        "mute": cut and picked and not heard,
        "app stopped": cut and heard and late >= limits["MICFX_APP_MS"],
        "music": mixed and heard,
        "track with a gap": reads and gap and voice and not cut and not mixed,
        "track stopped": left and on and stopped >= limits["MICFX_PISTA_MS"],
        "track off": left and not on,
    }


def test_the_sequence_brings_out_each_thing_the_filter_does(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def whole(memory: Memory) -> dict[str, object]:
        ring = memory.copy()
        seen(memory)
        assert (memory == ring).all()
        owner = ring[FIELDS["voz_dono"]].view(np.uint32)[0]
        return {"ring": ring.view(LAYOUT.ring)[0], "owner": owner}

    held = Mock(wraps=clock)
    monkeypatch.setattr(compare, "clock", held)
    monkeypatch.setattr(compare, "seen", whole)
    count, kinds, sizes = Counter[str](), set[Any](), list[int]()
    was: Any = None
    for name, got in compare.play(0):
        now: Any = got
        kind = dll().bench_alive()
        if "samples" in now:
            sizes.append(int(name.split(", ")[3].split()[0]))
            sound = np.frombuffer(now["samples"], np.float32).reshape(sizes[-1], -1)
            assert np.isfinite(sound).all()
            things = did(name, was, now, sound)
            count.update({thing: bool(done) for thing, done in things.items()})
            kind = now["ring"]["leitor"]["taxa"][0], sound.shape[1], kind
        kinds.add(kind)
        was = now
    assert min(count.values()) > 0, count
    assert {each.id for each in effects()} < count.keys()
    assert kinds == {*product((16000, 44100, 48000), (1, 2), (1, 2)), 0, 1, 2}
    assert sorted(sizes) == [*range(1, 961)]
    first, *_, last = held.mock_calls
    assert (first, last) == (call(LAYOUT.constants["MICFX_APP_MS"]), call(-1))


def test_a_build_and_its_copy_give_the_same_with_owners_of_other_numbers(
    copied: Path,
) -> None:
    next(compare.play(0))
    assert difference(BUILT.get(), copied, 0) == ""


def as_it_came(heard: list[Any], marked: bool, _: bool) -> Heard:
    return heard, marked


def found(
    copied: Path,
    monkeypatch: pytest.MonkeyPatch,
    spoil: Spoil = as_it_came,
    part: slice = slice(0),
    refusing: tuple[bool, ...] = (),
) -> list[str]:
    """What `difference` says around the name of the second block. Both builds give that
    block through `spoil`, the copy also turns that part of the ring, and those in
    `refusing` refuse it. Both leave a sample of the first block unwritten."""
    blocks, closed = list[int](), set[Path]()

    class Spoiled(Bench):
        def block(self, voice: Any, silent: bool = False) -> Heard:
            heard, marked = super().block(voice, silent)
            blocks.append(len(voice))
            if len(blocks) <= 2:
                return [[np.nan], *heard[1:]], marked
            if (copy := BUILT.get() == copied) in refusing:
                raise OSError("refused")
            return spoil(heard, marked, copy)

        def close(self) -> None:
            closed.add(BUILT.get())
            super().close()

    def turned(memory: Memory) -> dict[str, object]:
        if len(blocks) == 4:
            memory[part] = not memory[part].any()
        return seen(memory)

    monkeypatch.setattr(compare, "Bench", Spoiled)
    monkeypatch.setattr(compare, "seen", turned)
    said = difference(BUILT.get(), copied, 0)
    assert closed == {BUILT.get(), copied}
    block = rf"48000 Hz, channels 1, copies 1, {blocks[2]} frames on copy 0, [^:;]+"
    return re.split(block, said)


def test_what_one_build_gives_otherwise_is_named_with_its_block(
    copied: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = partial(found, copied, monkeypatch)
    for name, part in FIELDS.items():
        assert said(part=part) == ["", f": {name}"]
    assert sum(part.stop - part.start for part in FIELDS.values()) == LAYOUT.size
    for start in range(FIELDS["leitor"].start, FIELDS["leitor"].stop, 4):
        assert said(part=slice(start, start + 4)) == ["", ": leitor"]
    assert said(lambda _, m, copy: ([[-0.0 if copy else 0.0]], m)) == ["", ": samples"]
    assert said(lambda _, m, copy: ([[np.nan if copy else 0]], m)) == ["", ": samples"]
    assert said(lambda heard, m, copy: (heard[copy:], m)) == ["", ": samples"]
    assert said(lambda heard, m, copy: (heard, m ^ copy)) == ["", ": silence mark"]


def test_a_call_that_one_build_refuses_differs_and_one_that_both_refuse_stops(
    copied: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    said = partial(found, copied, monkeypatch)
    assert said(refusing=(True,)) == ["before: ", "; after: refused"]
    assert said(refusing=(False,)) == ["before: refused; after: ", ""]
    with pytest.raises(OSError, match=r"^refused$"):
        said(refusing=(False, True))
    monkeypatch.setattr(compare, "open_existing", Mock(return_value=None))
    with pytest.raises(OSError, match=r"^no ring$"):
        difference(BUILT.get(), copied, 0)
    assert dll().bench_alive() == 0


def test_the_command_runs_10_seeds_and_fails_at_the_first_difference(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    before, missing = BUILT.get(), tmp_path / "bench.dll"
    monkeypatch.setattr(sys, "argv", ["compare.py", str(before), str(missing)])
    with pytest.raises(SystemExit) as stopped:
        runpy.run_path(compare.__file__, run_name="__main__")
    opened = "48000 Hz, channels 1, copies 1, open"
    assert str(stopped.value).startswith(f"seed 0: before: {opened}; after: ")
    same = Mock(return_value="")
    monkeypatch.setattr(compare, "difference", same)
    compare.main(before, missing)
    assert same.mock_calls == [call(before, missing, seed) for seed in range(10)]
    assert capsys.readouterr().out.splitlines()[9:] == ["seed 9: no difference"]
