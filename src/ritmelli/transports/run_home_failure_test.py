import pytest
from aiohttp import web

from ritmelli.transports import run
from ritmelli.transports.run_home_test import LOCAL, Network, url, went


class Broken(Network):
    def __init__(
        self, addresses: list[str | None], siteless: set[int], nameless: set[int]
    ) -> None:
        super().__init__(addresses, set(), set())
        self.siteless = siteless
        self.nameless = nameless

    async def site(self, runner: web.AppRunner, address: str, port: int, /) -> run.Home:
        if self.round in self.siteless:
            raise RuntimeError(f"no site on {address}")
        return await super().site(runner, address, port)

    def name(self) -> str:
        if self.round in self.nameless:
            raise RuntimeError("no name")
        return super().name()


def stacks(caplog: pytest.LogCaptureFixture) -> list[tuple[str, str]]:
    return [
        (record.name, str(record.exc_info and record.exc_info[1]))
        for record in caplog.records
    ]


def test_an_error_leaves_one_stack_until_a_try_works_and_the_site_opens_on_a_later_one(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    network = went(monkeypatch, Broken(["a", "a", "a", "b", "b"], {1, 2, 4}, set()))
    assert network.done == ["opened a:8799", "closed a", "opened b:8799"]
    assert network.posted == [url("a"), url("b")]
    a, b = LOCAL | {"a:8799"}, LOCAL | {"b:8799"}
    assert network.hosts == [LOCAL, LOCAL, a, LOCAL, b]
    assert network.waited == [3.0] * 5
    assert stacks(caplog) == [("home", "no site on a"), ("home", "no site on b")]


def test_an_address_that_failed_to_be_shown_is_shown_on_the_next_try_with_the_same_site(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    network = went(monkeypatch, Broken(["a", "a"], set(), {1}))
    assert network.done == ["opened a:8799"]
    assert network.posted == [url("a")]
    assert stacks(caplog) == [("home", "no name")]
