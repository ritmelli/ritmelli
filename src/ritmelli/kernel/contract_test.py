from pathlib import Path

import pytest

from ritmelli.kernel.command import discover
from ritmelli.kernel.command_test import features
from ritmelli.kernel.contract import contract

STATE = """
from dataclasses import dataclass

from ritmelli.kernel import Message, Role, shown, slice_, unseen


@dataclass(frozen=True)
class Item:
    qid: str


@slice_
@dataclass(frozen=True)
class QueueState:
    items: tuple[Item, ...] = shown((), to={Role.PHONE, Role.REMOTE})
    error: Message | None = None
    measured: tuple[str, ...] = unseen(())
"""
PLAY_QUEUED = """
from dataclasses import dataclass
from typing import Literal

from ritmelli.kernel import Command, Outcome, Result, Role, State, command


@command(roles={Role.PC, Role.REMOTE}, example={"qid": "q1"})
@dataclass(frozen=True)
class PlayQueued(Command):
    qid: str
    where: Literal["now", "next"] = "next"

    def apply(self, state: State, /) -> Outcome[Result]:
        return Outcome(state)
"""
MESSAGES = """
["queue.empty"]
en = "Nothing follows {title}."
pt = "Nada vem depois de {title}."
"""


def test_the_contract_types_each_field_and_carries_each_message(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = {
        "queue/state.py": STATE,
        "queue/play_queued.py": PLAY_QUEUED,
        "queue/messages.toml": MESSAGES,
    }
    registry = discover(features(tmp_path, monkeypatch, "planted_contract", files))
    made = contract(registry)
    messages = made.pop("messages")
    assert messages["queue.empty"] == {
        "params": ["title"],
        "en": "Nothing follows {title}.",
        "pt": "Nada vem depois de {title}.",
    }
    assert messages["kernel.bad_argument"]["params"] == ["name", "reason"]
    assert made == {
        "protocol": 0,
        "api": 2,
        "commands": {
            "play_queued": {
                "feature": "queue",
                "file": "features/queue/play_queued.py",
                "roles": ["pc", "remote"],
                "args": {
                    "qid": {"type": "str"},
                    "where": {"type": "Literal['now', 'next']", "default": "'next'"},
                },
                "example": {"qid": "q1"},
                "timeout": 10.0,
                "filled": True,
            }
        },
        "slices": {
            "queue": {
                "items": {
                    "type": "tuple[Item, ...]",
                    "default": "()",
                    "shown": ["phone", "remote"],
                },
                "error": {"type": "Message | None", "default": "None"},
                "measured": {
                    "type": "tuple[str, ...]",
                    "default": "()",
                    "unseen": True,
                },
            }
        },
        "types": {"queue": {"Item": {"qid": {"type": "str"}}}},
    }
