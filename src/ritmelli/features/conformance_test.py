from collections.abc import Iterator
from dataclasses import is_dataclass
from importlib.resources import files
from typing import Any, get_args, get_type_hints

import pytest
from aiohttp import ClientTimeout

import ritmelli.features
from ritmelli.features.queue.state import Entry, QueueState
from ritmelli.kernel import LocalPath, Role, State
from ritmelli.kernel.command import discover
from ritmelli.kernel.effect import EFFECT_PACKAGES, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.kernel.state import visible
from ritmelli.transports.http_local import REQUEST_ID
from ritmelli.transports.http_local_test import Client, served

REGISTRY = discover(ritmelli.features)
ROLE = "X-Role"
WAIT = ClientTimeout(total=1)
PROOF = "Write one: docs/CONTRIBUTING.md, Its proof."

type Said = tuple[int, dict[str, Any]]


@pytest.fixture
def keeper() -> Iterator[Keeper]:
    kept = Keeper(REGISTRY, executors("mock", EFFECT_PACKAGES), State())
    kept.start()
    yield kept
    kept.stop()


def sent(keeper: Keeper, name: str, asked: list[tuple[Role, str]], /) -> list[Said]:
    path = f"/api/command/{name}"
    args = REGISTRY.commands[name].EXAMPLE or {}

    async def talk(client: Client) -> list[Said]:
        said: list[Said] = []
        for role, request_id in asked:
            headers = {ROLE: role.value, REQUEST_ID: request_id}
            async with client.post(
                path, json=args, headers=headers, timeout=WAIT
            ) as response:
                said.append((response.status, await response.json()))
        return said

    given = keeper, {"commands": REGISTRY.commands}
    return served(given, lambda each: Role(each.headers[ROLE]), talk)


def verdict(status: int, said: dict[str, Any], /) -> str:
    key = said["error"]["key"] if status >= 400 else ""
    refused = status == 409
    return "answered" if status < 400 or refused else f"{status} {key}"


def holds_a_path(kind: object, walked: frozenset[object], /) -> bool:
    if kind in walked:
        return False
    inner = get_type_hints(kind).values() if is_dataclass(kind) else get_args(kind)
    walk = walked | {kind}
    return kind is LocalPath or any(holds_a_path(each, walk) for each in inner)


@pytest.mark.parametrize("name", sorted(REGISTRY.commands))
def test_each_command_has_roles_and_an_example_only_when_it_is_filled(
    name: str,
) -> None:
    kind = REGISTRY.commands[name]
    assert kind.ROLES
    assert (kind.EXAMPLE is not None) == hasattr(kind, "apply")


def test_each_filled_command_has_a_proof_script_next_to_it() -> None:
    filled = sorted(
        kind.__module__.rpartition(".")
        for kind in REGISTRY.commands.values()
        if hasattr(kind, "apply")
    )
    missing = [
        f"{package.removeprefix('ritmelli.').replace('.', '/')}/{name}.py is filled"
        f" and has no {name}.proof.toml next to it."
        for package, _, name in filled
        if not files(package).joinpath(f"{name}.proof.toml").is_file()
    ]
    assert filled
    assert missing == [], "\n".join([*missing, PROOF])


@pytest.mark.parametrize("name", sorted(REGISTRY.commands))
def test_each_role_of_a_command_gets_its_answer_and_any_other_role_a_403(
    keeper: Keeper, name: str
) -> None:
    kind = REGISTRY.commands[name]
    answer = "answered" if hasattr(kind, "apply") else "501 kernel.not_implemented"
    said = sent(keeper, name, [(role, "") for role in Role])
    assert [verdict(*each) for each in said] == [
        answer if role in kind.ROLES else "403 kernel.not_allowed" for role in Role
    ]


@pytest.mark.parametrize(
    "name",
    [
        n
        for n, k in sorted(REGISTRY.commands.items())
        if Role.REMOTE in k.ROLES and hasattr(k, "apply")
    ],
)
def test_a_remote_example_sent_twice_with_one_id_applies_once(
    keeper: Keeper, name: str
) -> None:
    first, again = sent(keeper, name, [(Role.REMOTE, "again")] * 2)
    assert first == again
    assert keeper.submit("", {}, Role.PC, "").result(1).rev == first[1]["rev"]


def test_the_keeper_waits_the_timeout_of_a_search_a_request_and_a_stream(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch
) -> None:
    waits: list[float] = []

    def arm(_reply: object, seconds: float, _then: object, /) -> None:
        waits.append(seconds)

    monkeypatch.setattr("ritmelli.kernel.keeper.expire", arm)
    entries = (Entry("q1", "mock:one", "One"), Entry("q2", "mock:two", "Two"))
    queue = QueueState(items=entries)
    kept = Keeper(REGISTRY, executors("mock", EFFECT_PACKAGES), State().put(queue))
    request.addfinalizer(kept.stop)
    kept.start()
    asked = {
        "search": {"text": "one"},
        "request": {"text": "zzz"},
        "skip": {},
        "play_queued": {"qid": "q2"},
    }
    for name, args in asked.items():
        kept.submit(name, args, Role.PC, "").result(1)
    assert waits == [REGISTRY.commands[name].TIMEOUT for name in asked]


def test_no_role_but_the_pc_sees_a_local_path() -> None:
    state = State({kind: kind() for kind in REGISTRY.slices})
    hints = {k.__module__.split(".")[2]: get_type_hints(k) for k in REGISTRY.slices}
    shown = [
        hints[feature][field]
        for role in (Role.PHONE, Role.REMOTE, Role.PUBLIC)
        for feature, seen in visible(state, role).items()
        for field in seen
    ]
    assert shown
    assert [kind for kind in shown if holds_a_path(kind, frozenset())] == []
