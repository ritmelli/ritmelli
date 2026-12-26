import importlib
from dataclasses import FrozenInstanceError, dataclass
from pathlib import Path

import pytest

from ritmelli.kernel import LocalPath, Role, State, shown, slice_
from ritmelli.kernel.state import visible

MIX = """
from dataclasses import dataclass

from ritmelli.kernel import LocalPath, Message, Role, shown, slice_, unseen


@slice_
@dataclass(frozen=True)
class MixState:
    volume: float = shown(0.6, to={Role.PHONE, Role.REMOTE})
    error: Message | None = shown(None, to={Role.PHONE})
    folder: LocalPath = LocalPath("music")
    measured: tuple[str, ...] = unseen(())
"""
UNMARK = " Leave the field unmarked: only the pc sees it."
FREEZE = (
    " is not a frozen dataclass. Write @dataclass(frozen=True) right under @slice_."
)


@dataclass(frozen=True)
class Track:
    title: str
    path: LocalPath


def test_each_role_sees_only_the_fields_shown_to_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    feature = tmp_path / "planted_slices" / "features" / "mix"
    feature.mkdir(parents=True)
    (feature / "state.py").write_text(MIX, "utf-8")
    monkeypatch.syspath_prepend(tmp_path)
    mix = importlib.import_module("planted_slices.features.mix.state").MixState
    state = State().put(mix(volume=0.7, measured=("r1",)))
    assert state[mix].measured == ("r1",)
    assert [role.value for role in Role] == ["pc", "phone", "public", "remote"]
    assert visible(state, Role.PUBLIC) == {"mix": {}}
    assert visible(state, Role.REMOTE) == {"mix": {"volume": 0.7}}
    assert visible(state, Role.PHONE) == {"mix": {"volume": 0.7, "error": None}}
    assert visible(state, Role.PC) == {
        "mix": {"volume": 0.7, "error": None, "folder": "music"}
    }


def test_a_slice_reads_as_its_default_until_one_is_put() -> None:
    @slice_
    @dataclass(frozen=True)
    class Count:
        n: int = 0

    first = State()
    second = first.put(Count(n=1))
    assert first[Count] == Count()
    assert second.put(Count(n=2))[Count] == Count(n=2)
    with pytest.raises(FrozenInstanceError):
        delattr(second, "slices")


def test_a_local_path_shown_to_a_role_is_refused() -> None:
    with pytest.raises(TypeError) as direct:

        @slice_
        @dataclass(frozen=True)
        class Library:
            where: LocalPath = shown(LocalPath(""), to={Role.REMOTE})

    with pytest.raises(TypeError) as nested:

        @slice_
        @dataclass(frozen=True)
        class Queue:
            items: tuple[Track, ...] = shown((), to={Role.PHONE})

    assert str(direct.value) == f"Library.where: a local path is never shown.{UNMARK}"
    assert str(nested.value) == f"Queue.items: a local path is never shown.{UNMARK}"


def test_a_slice_that_is_not_itself_a_frozen_dataclass_is_refused() -> None:
    class Plain:
        n: int = 0

    @dataclass
    class Loose:
        n: int = 0

    class Inherited(Track):
        n: int = 0

    for kind in (Plain, Loose, Inherited):
        with pytest.raises(TypeError) as refused:
            slice_(kind)
        assert str(refused.value) == f"{kind.__name__}{FREEZE}"
