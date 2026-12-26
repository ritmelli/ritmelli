import re
import runpy
import shutil
import sys
from collections import Counter
from itertools import pairwise, product
from pathlib import Path
from typing import Any
from unittest.mock import Mock, call

import compare
import numpy as np
import pytest
from bench import BUILT, Bench, clock, dll
from compare import ANOTHER, FIELDS, LAYOUT, MICROPHONE, difference, seen

from ritmelli.audio.ring import target_of
from ritmelli.features.voice.ops.effects import effects

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="a Windows DLL")

HEARD = [[0.0]], False


@pytest.fixture
def copied(tmp_path: Path) -> Path:
    """The same build in a file of its own, which Windows loads as another DLL."""
    return Path(shutil.copyfile(BUILT.get(), tmp_path / "bench.dll"))


def did(name: str, was: Any, now: Any, sound: Any) -> dict[str, Any]:
    """What an instance did in the block of that name, from the ring before and after it
    and from the sound that came out."""
    rate, effect = int(name.split()[0]), name.split(", ")[4]
    old, new, heard = was["ring"], now["ring"], sound.any()
    before, after = old["leitor"], new["leitor"]
    assert {new["voz_taxa"], *after["taxa"]} == {0, rate}
    assert new["preset"][: new["preset_n"]].tobytes() == compare.preset(effect, rate)
    assert new["escrito"] == old["escrito"] or "music" in name
    mixed = ((before["dono"] == after["dono"]) & (before["lido"] < after["lido"])).any()
    read, reads = ((ring["pista_lido"] > 0).any() for ring in (old, new))
    late = after["batida"].max() - new["batida_app"] >= LAYOUT.constants["MICFX_APP_MS"]
    wrote, changed = (new[each] > old[each] for each in ("voz_escrito", "fx_escrito"))
    voice, picked = "silence" not in name, new["alvo"] == target_of(MICROPHONE)
    assert picked or not (mixed or wrote or changed)
    cut, left = voice and new["sem_voz"], picked and read and not reads
    gap = sound[0].any() and not sound[-1].any()
    return {
        effect: effect == "none" or changed,
        "raw voice": wrote,
        "takeover": was["owner"] and now["owner"] not in (0, was["owner"]),
        "silence mark": picked and now["silence mark"],
        "silence of the filter in the host": now["silence mark"] and (sound == 1).all(),
        "unpicked": cut and heard and new["alvo"] == target_of(ANOTHER),
        "mute": cut and picked and not heard,
        "muted effect on the host": cut and changed and "on host" in name,
        "app stopped": cut and heard and late,
        "music": mixed and heard,
        "music alone": mixed and heard and cut and not late,
        "track with a gap": reads and gap and voice and not cut and not mixed,
        "track stopped": left and new["pista_ligada"],
        "track off": left and not new["pista_ligada"],
    }


def test_a_sequence_shows_all_the_filters_do(monkeypatch: pytest.MonkeyPatch) -> None:
    def whole(memory: Any) -> dict[str, object]:
        ring = memory.copy()
        seen(memory)
        assert (memory == ring).all()
        owner = ring[FIELDS["voz_dono"]].view(np.uint32)[0]
        return {"ring": ring.view(LAYOUT.ring)[0], "owner": owner}

    held = Mock(wraps=clock)
    monkeypatch.setattr(compare, "clock", held)
    monkeypatch.setattr(compare, "seen", whole)
    count, ends, sizes = Counter[str](), Counter[Any](), list[int]()
    kinds, parts, was = set[Any](), set[Any](), None
    for name, got in compare.play(0):
        now: Any = got
        rate, _, _, block, *_ = name.split(", ")
        if "samples" in now:
            size, who = block.split(" frames on ")
            sizes.append(int(size))
            sound = np.frombuffer(now["samples"], np.float32).reshape(sizes[-1], -1)
            assert np.isfinite(sound).all()
            things = did(name, was, now, sound)
            count.update({thing: bool(done) for thing, done in things.items()})
            kinds.add((rate, sound.shape[1], who))
            parts.update((who, part) for part in ("raw voice", "music") if things[part])
        else:
            ends[block, dll().bench_alive() > 0] += 1
        was = now
    assert min(count.values()) > 0, count
    assert {each.id for each in effects()} < count.keys()
    assert (len(sizes), {*sizes}) == (1280, {*range(1, 961)})
    assert ends == {("open", True): 18, ("close", True): 12, ("close", False): 18}
    instances = "filter", "first", "second", "voice only", "host"
    assert kinds == {*product(("48000 Hz", "44100 Hz", "16000 Hz"), (1, 2), instances)}
    both = product(instances[:3], ("raw voice", "music"))
    assert parts == {*both, ("voice only", "raw voice"), ("host", "music")}
    times = [each.args[0] for each in held.mock_calls]
    assert (times[0], times[-1]) == (LAYOUT.constants["MICFX_APP_MS"], -1)
    assert {b - a for a, b in pairwise(times) if min(a, b) > 0} == {249, 250, 251}


def test_a_build_and_its_copy_agree_with_owners_of_other_numbers(copied: Path) -> None:
    next(compare.play(0))
    assert difference(BUILT.get(), copied, 0) == ""


@pytest.fixture
def said(copied: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """What `difference` says around the name of the second block, to which the build
    and its copy give these answers. The copy also turns that part of the ring. Both
    leave a sample of the first block unwritten."""

    def asked(*answers: object, part: slice = slice(0)) -> list[str]:
        blocks, closed = list[int](), set[Path]()
        second = Mock(side_effect=answers or [HEARD, HEARD])

        class Spoiled(Bench):
            def block(self, voice: Any, silent: bool = False) -> Any:
                heard, marked = super().block(voice, silent)
                blocks.append(len(voice))
                return second() if len(blocks) > 2 else ([[np.nan], *heard[1:]], marked)

            def close(self) -> None:
                closed.add(BUILT.get())
                super().close()

        def turned(memory: Any) -> dict[str, object]:
            if len(blocks) == 4:
                memory[part] = not memory[part].any()
            return seen(memory)

        monkeypatch.setattr(compare, "Bench", Spoiled)
        monkeypatch.setattr(compare, "seen", turned)
        said = difference(BUILT.get(), copied, 0)
        assert closed == {BUILT.get(), copied}
        block = rf"48000 Hz, channels 1, filter, {blocks[2]} frames on filter, [^:;]+"
        return re.split(block, said)

    return asked


def test_what_one_build_gives_otherwise_is_named_with_its_block(said: Any) -> None:
    for name, part in FIELDS.items():
        assert said(part=part) == ["", f": {name}"]
    assert sum(part.stop - part.start for part in FIELDS.values()) == LAYOUT.size
    for start in range(FIELDS["leitor"].start, FIELDS["leitor"].stop, 4):
        assert said(part=slice(start, start + 4)) == ["", ": leitor"]
    assert said(HEARD, ([[-0.0]], False)) == ["", ": samples"]
    assert said(HEARD, ([[np.nan]], False)) == ["", ": samples"]
    assert said(HEARD, ([[0.0], [0.0]], False)) == ["", ": samples"]
    assert said(HEARD, ([[0.0]], True)) == ["", ": silence mark"]


def test_a_call_that_one_build_refuses_differs_and_one_that_both_refuse_stops(
    said: Any, copied: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = OSError("refused")
    assert said(HEARD, refused) == ["before: ", "; after: refused"]
    assert said(refused, HEARD) == ["before: refused; after: ", ""]
    with pytest.raises(OSError, match=r"^refused$"):
        said(refused, refused)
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
    opened = "48000 Hz, channels 1, filter, open"
    assert str(stopped.value).startswith(f"seed 0: before: {opened}; after: ")
    same = Mock(return_value="")
    monkeypatch.setattr(compare, "difference", same)
    compare.main(before, missing)
    assert same.mock_calls == [call(before, missing, seed) for seed in range(10)]
    assert capsys.readouterr().out.splitlines()[9:] == ["seed 9: no difference"]
