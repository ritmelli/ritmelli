import asyncio
import socket
import threading
from collections.abc import Sequence
from pathlib import Path

import pytest
from aiohttp import web

from ritmelli.features.pairing.state import HomeUrlChanged
from ritmelli.kernel import Emit, Event
from ritmelli.machine import single_instance
from ritmelli.ports.network.run import HomeAdapter
from ritmelli.ports.window import run as window
from ritmelli.sources import children
from ritmelli.storage.legacy import folder
from ritmelli.transports import run
from ritmelli.transports.run_test import cold, quiet

LOCAL = {"127.0.0.1:8799", "localhost:8799"}


class Ended(BaseException):
    pass


class Network:
    def __init__(
        self,
        addresses: Sequence[str | None],
        refused: set[int] | set[str],
        falls: set[int],
        error: type[Exception] = OSError,
        adapters: Sequence[list[HomeAdapter]] = (),
        phones: Sequence[str] = (),
        disconnected: int = 0,
    ) -> None:
        self.addresses = addresses
        self.refused = refused
        self.falls = falls
        self.error = error
        self.adapters = adapters
        self.phones = phones
        self.disconnected = disconnected
        self.phone_hosts: set[str] = set()
        self.round = 0
        self.allowed = set(LOCAL)
        self.done: list[str] = []
        self.posted: list[Event] = []
        self.hosts: list[set[str]] = []
        self.waited: list[float] = []

    def home_adapters(self) -> list[HomeAdapter]:
        if self.round == len(self.addresses):
            raise Ended
        self.round += 1
        if self.round == self.disconnected:
            self.phone_hosts.clear()
        return self.adapters[self.round - 1] if self.adapters else []

    def address(self) -> str | None:
        return self.addresses[self.round - 1]

    async def site(
        self, _runner: web.AppRunner, address: str, port: int, /
    ) -> run.Home:
        if self.round in self.refused or address in self.refused:
            raise self.error(f"no {address}")
        self.done.append(f"opened {address}:{port}")
        if address in self.phones:
            self.phone_hosts.add(f"{address}:{port}")

        async def close() -> None:
            assert f"{address}:{port}" not in self.allowed
            self.done.append(f"closed {address}")

        return run.Home(address, lambda: self.round in self.falls, close)

    async def sleep(self, seconds: float, /) -> None:
        self.waited.append(seconds)
        self.hosts.append(set(self.allowed))


def went(monkeypatch: pytest.MonkeyPatch, network: Network) -> Network:
    monkeypatch.setattr(run, "routed_address", network.address)
    monkeypatch.setattr(run, "home_adapters", network.home_adapters)
    monkeypatch.setattr(run, "home_site", network.site)
    monkeypatch.setattr(run, "sleep", network.sleep)
    monkeypatch.setattr(socket, "gethostname", lambda: "RITMELLI-PC")

    async def going() -> None:
        loop, runner = asyncio.get_running_loop(), web.AppRunner(web.Application())
        came = network.phone_hosts.copy, network.phone_hosts.discard
        posted = network.posted.append
        await run.at_home(
            run.Served(8799, network.allowed, *came, runner, loop, loop.stop, posted)
        )

    with pytest.raises(Ended):
        asyncio.run(going())
    return network


def url(address: str | None) -> HomeUrlChanged:
    page = address and f"http://{address}:8799/t/ritmelli/"
    return HomeUrlChanged(page, address and "RITMELLI-PC")


def test_the_site_follows_the_address_and_so_do_the_hosts_and_the_address_and_name_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    network = went(monkeypatch, Network(["a", "a", "b", None], set(), set()))
    assert network.done == ["opened a:8799", "closed a", "opened b:8799", "closed b"]
    assert network.posted == [url("a"), url("b"), url(None)]
    a, b = LOCAL | {"a:8799"}, LOCAL | {"b:8799"}
    assert network.hosts == [a, a, b, LOCAL]
    assert network.waited == [3.0] * 4


def test_a_site_that_fell_opens_again_on_the_same_address_and_nothing_is_shown(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    network = went(monkeypatch, Network(["a", "a", "a"], set(), {2}))
    assert network.done == ["opened a:8799", "closed a", "opened a:8799"]
    assert network.posted == [url("a")]
    assert network.hosts == [LOCAL | {"a:8799"}] * 3


def test_a_site_that_fails_to_open_is_tried_again_and_said_once_per_run_of_failures(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    tried = Network(["a", "a", "a", "a", "b", "b", "a"], {1, 2, 4, 5, 7}, {4})
    network = went(monkeypatch, tried)
    assert network.done == ["opened a:8799", "closed a", "opened b:8799", "closed b"]
    assert network.posted == [url("a"), url(None), url("b"), url(None)]
    at_a, at_b = LOCAL | {"a:8799"}, LOCAL | {"b:8799"}
    assert network.hosts == [LOCAL, LOCAL, at_a, LOCAL, LOCAL, at_b, LOCAL]
    a, b = (f"home network: no site on {each}:8799: no {each}\n" for each in "ab")
    assert capsys.readouterr().err == a + a + b + a


def test_the_home_address_is_the_one_of_the_default_route_but_loopback_or_link_local(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked: list[object] = []
    given: list[str] = ["192.0.2.5", "127.0.0.1", "169.254.7.7", ""]

    class Probe:
        def __init__(self, family: int, kind: int, /) -> None:
            asked.append((family, kind))

        def __enter__(self) -> "Probe":
            return self

        def __exit__(self, *_: object) -> None:
            pass

        def connect(self, address: tuple[str, int], /) -> None:
            asked.append(address)
            if not given[0]:
                raise OSError("no route")

        def getsockname(self) -> tuple[str, int]:
            return given.pop(0), 50000

    monkeypatch.setattr(socket, "socket", Probe)
    found = [run.home_address([], None) for _ in range(4)]
    assert found == ["192.0.2.5", None, None, None]
    assert asked == [(socket.AF_INET, socket.SOCK_DGRAM), ("192.0.2.1", 9)] * 4


def test_a_home_site_listens_on_its_address_and_falls_once_its_socket_closed() -> None:
    async def opened_and_closed() -> list[object]:
        runner = web.AppRunner(web.Application())
        await runner.setup()
        home = await run.home_site(runner, "127.0.0.1", 0)
        seen: list[object] = [home.address, home.fell()]
        seen.append([each[0] for each in runner.addresses])
        await home.close()
        seen += [home.fell(), runner.addresses]
        await runner.cleanup()
        return seen

    assert asyncio.run(opened_and_closed()) == [
        "127.0.0.1",
        False,
        ["127.0.0.1"],
        True,
        [],
    ]


def test_the_run_mode_watches_the_home_network_and_stops_before_the_site_closes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    slept = threading.Event()
    done: list[str] = []

    async def sleep(_seconds: float, /) -> None:
        slept.set()
        try:
            await asyncio.get_running_loop().create_future()
        except asyncio.CancelledError:
            done.append("stopped")
            raise

    def claim(name: str, /) -> str:
        return name

    def show(_url: str, _title: str, _data_folder: Path, _post: Emit, /) -> None:
        slept.wait(1)

    monkeypatch.setattr(folder, "base", lambda: tmp_path)
    monkeypatch.setattr(children, "warm", cold)
    quiet(monkeypatch, [])
    monkeypatch.setattr(run, "PORT", 0)
    monkeypatch.setattr(single_instance, "claim", claim)
    monkeypatch.setattr(window, "show", show)
    monkeypatch.setattr(run, "routed_address", lambda: None)
    monkeypatch.setattr(run, "sleep", sleep)
    run.main([])
    assert done == ["stopped"]
