import re
import runpy
import shutil
import sys
from collections import Counter
from functools import cache
from itertools import islice, pairwise, product
from pathlib import Path
from typing import Any
from unittest.mock import Mock, call

import compare
import numpy as np
import pytest
from bench import BUILT, Bench, clock, dll
from compare import FIELDS, LAYOUT, answers, difference, seen
from filter_test import ANOTHER, MICROPHONE, pytestmark

from ritmelli.audio.ring import target_of
from ritmelli.features.voice.ops.effects import effects
from ritmelli.features.voice.ops.preset_of import preset_of

pytestmark = [pytestmark, pytest.mark.timeout(60)]
HEARD = [[0.0]], False
BLOCKS = 1328
expected = cache(preset_of)


@pytest.fixture
def copied(tmp_path: Path) -> Path:
    """The same build in a file of its own, which Windows loads as another DLL."""
    return shutil.copyfile(BUILT.get(), tmp_path / "bench.dll")


def did(name: str, was: Any, now: Any, sound: Any) -> dict[str, Any]:
    """What an instance did in that block, from the ring around it and what came out."""
    rate, effect = int(name.split()[0]), name.split(", ")[4]
    old, new, heard = was["ring"], now["ring"], sound.any()
    before, after = old["leitor"], new["leitor"]
    assert {new["voz_taxa"], *after["taxa"]} == {0, rate}
    assert new["preset"][: new["preset_n"]].tobytes() == expected(effect, rate)
    assert new["escrito"] == old["escrito"] or "music" in name
    mixed = ((before["dono"] == after["dono"]) & (before["lido"] < after["lido"])).any()
    read, reads = ((ring["pista_lido"] > 0).any() for ring in (old, new))
    beats = new["batida_app"], new["pista_batida"]
    late, stopped = (after["batida"].max() - each >= 1000 for each in beats)
    wrote, changed = (new[each] > old[each] for each in ("voz_escrito", "fx_escrito"))
    voice, picked = "silence" not in name, new["alvo"] == target_of(MICROPHONE)
    assert picked or not (mixed or wrote or changed)
    assert "no app" in name or picked != ("unpicked" in name)
    assert "no changer" in name or new["pista_ligada"] == ("voice track" in name)
    cut, left = voice and new["sem_voz"], picked and read and not reads
    gap, loud = sound[:99].all() and not sound[-1].any(), abs(sound).max() > 0.9
    apart, held = (sound[:, 0] != sound[:, -1]).any(), len(sound) == rate
    rings = held and heard and not (voice or mixed)
    tops = abs(sound).reshape(100, -1).max(1) if held else np.zeros(100)
    return {
        effect: held and (effect == "none" or changed),
        "swell": voice and effect == "none" and tops[[0, -1]].max() * 9 < tops[50],
        "echo": effect == "eco" and rings,
        "beep": effect == "radio-policia" and rings and abs(sound[-1]).max() < 1e-5,
        "raw voice": wrote,
        "voice in two channels": wrote and apart and sound.all() and not mixed,
        "takeover": was["owner"] and now["owner"] not in (0, was["owner"]),
        "silence mark": picked and now["silence mark"],
        "silence of the filter in the host": now["silence mark"] and (sound == 1).all(),
        "unpicked": cut and heard and new["alvo"] == target_of(ANOTHER),
        "mute": cut and picked and not heard,
        "muted effect on the host": cut and changed and "on host" in name,
        "app stopped": cut and heard and late,
        "music": mixed and loud and old["escrito"] > LAYOUT.constants["MICFX_QUADROS"],
        "music alone": mixed and apart and sound[0].all() and cut and not late,
        "track with a gap": reads and gap and voice and not cut and not mixed,
        "track stopped": left and stopped and new["pista_ligada"],
        "track off": left and not new["pista_ligada"],
    }


def test_a_sequence_shows_all_the_filters_do(monkeypatch: pytest.MonkeyPatch) -> None:
    def whole(memory: Any) -> dict[str, object]:
        ring = memory.copy()
        assert seen(memory)["preset"] == ring[FIELDS["preset"]].tobytes()
        assert (memory == ring).all()
        owner = ring[FIELDS["voz_dono"]].view(np.uint32)[0]
        return {"ring": ring.view(LAYOUT.ring)[0], "owner": owner}

    held = Mock(wraps=clock)
    monkeypatch.setattr(compare, "clock", held)
    monkeypatch.setattr(compare, "seen", whole)
    count, end, sizes = Counter[str](), Counter[Any](), list[int]()
    kinds, parts, was = set[Any](), set[Any](), dict[str, Any]()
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
            places: set[Any] = {*now["ring"]["leitor"]["dono"]}
            end[block, dll().bench_alive() > 0 or places != {0}] += 1
            if "again" in block and places - {*was["ring"]["leitor"]["dono"]}:
                parts.add((*block.split(" opened "),))
        was = now
    assert min(count.values()) > 0, count
    assert {each.id for each in effects()} < count.keys()
    assert (len(sizes), {*sizes}) == (BLOCKS, {*range(1, 961), 48000, 44100, 16000})
    assert (end["open", True], end["close", True], end["close", False]) == (18, 12, 18)
    instances = "filter", "first", "second", "voice only", "host"
    assert kinds == {*product(("48000 Hz", "44100 Hz", "16000 Hz"), (1, 2), instances)}
    rest = ("voice only", "raw voice"), ("host", "music"), ("host", "again")
    assert parts == {*product(instances[:3], ("raw voice", "music", "again")), *rest}
    times = [each.args[0] for each in held.mock_calls]
    assert (times[0], times[-1]) == (LAYOUT.constants["MICFX_APP_MS"], -1)
    steps = {b - a for a, b in pairwise(times) if min(a, b) > 0}
    assert steps == {249, 250, 251, 499, 500, 501}
    assert {v for k, v in LAYOUT.constants.items() if k[-2:] == "MS"} == {500, 1000}


def test_a_build_and_its_copy_agree_with_owners_of_other_numbers(copied: Path) -> None:
    firsts = [[*islice(answers(BUILT.get(), seed), 2)][1][0] for seed in (0, 1)]
    assert firsts[0] != firsts[1]
    assert difference(BUILT.get(), copied, 0) == ""


@pytest.fixture
def said(copied: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    """What `difference` says around the name of that block, if the two builds answer so
    and the copy turns that part of the ring. Each block before it has a NaN sample."""

    def asked(*answers: object, part: slice = slice(0), turn: int = 2) -> list[str]:
        blocks, closed = list[int](), set[Path]()
        chosen = Mock(side_effect=answers or [HEARD, HEARD])

        class Spoiled(Bench):
            def block(self, voice: Any, silent: bool = False) -> Any:
                heard, marked = super().block(voice, silent)
                blocks.append(len(voice))
                if len(blocks) > 2 * turn - 2:
                    return chosen()
                return [[np.nan] * voice.shape[1], *heard[1:]], marked

            def close(self) -> None:
                closed.add(BUILT.get())
                super().close()

        def turned(memory: Any) -> dict[str, object]:
            if len(blocks) == 2 * turn:
                memory[part] = not memory[part].any()
            return seen(memory)

        monkeypatch.setattr(compare, "Bench", Spoiled)
        monkeypatch.setattr(compare, "seen", turned)
        said = difference(BUILT.get(), copied, 0)
        assert closed == {BUILT.get(), copied}
        at = r"(?:48000 Hz, channels 1, filter|16000 Hz, channels 2, voice only and host)"
        return re.split(rf"{at}, {blocks[-1]} frames on (?:filter|host), [^:;]+", said)

    return asked


def test_what_one_build_gives_otherwise_is_named_with_its_block(said: Any) -> None:
    for name, part in FIELDS.items():
        assert said(part=part) == ["", f": {name}"]
        assert said(part=slice(part.stop - 4, part.stop)) == ["", f": {name}"]
    assert sum(part.stop - part.start for part in FIELDS.values()) == LAYOUT.size
    for start in range(FIELDS["leitor"].start, FIELDS["leitor"].stop, 4):
        assert said(part=slice(start, start + 4)) == ["", ": leitor"]
    assert said(HEARD, ([[-0.0]], False)) == ["", ": samples"]
    assert said(HEARD, ([[np.nan]], False)) == ["", ": samples"]
    assert said(HEARD, ([[0.0], [0.0]], False)) == ["", ": samples"]
    assert said(HEARD, ([[0.0]], True)) == ["", ": silence mark"]
    assert said(HEARD, ([[0.5]], True), turn=BLOCKS) == ["", ": samples, silence mark"]


def test_a_call_that_one_build_refuses_differs_and_one_that_both_refuse_stops(
    said: Any, copied: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = OSError("refused")
    assert said(HEARD, refused) == ["before: ", "; after: refused"]
    assert said(refused, HEARD) == ["before: refused; after: ", ""]
    assert said(refused, OSError("busy")) == ["before: refused; after: busy"]
    with pytest.raises(OSError, match=r"^refused$"):
        said(refused, refused)
    monkeypatch.setattr(compare, "open_existing", Mock(return_value=None))
    with pytest.raises(OSError, match=r"^no ring$"):
        difference(BUILT.get(), copied, 0)
    uneven = Mock(side_effect=[(("open", {}) for _ in range(n)) for n in (1, 2)])
    monkeypatch.setattr(compare, "answers", uneven)
    with pytest.raises(ValueError, match="longer"):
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
    lines = [f"seed {seed}: no difference" for seed in range(10)]
    assert capsys.readouterr().out.splitlines() == lines
