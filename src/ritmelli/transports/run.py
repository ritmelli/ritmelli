import asyncio
import gc
import logging
import secrets
import shutil
import socket
import sys
import threading
import webbrowser
from asyncio import sleep
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any, NamedTuple

from aiohttp import web

from ritmelli import diagnostics
from ritmelli.audio.run import meter
from ritmelli.audio.voice_changer.latency import latency_ms
from ritmelli.audio.voice_changer.speaker_pitch import hz_or_none
from ritmelli.diagnostics import uncaught
from ritmelli.diagnostics.box import boxed, railed
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.library.state import CoversDue, DownloadsLeft, LibraryState
from ritmelli.features.mix.state import MixState, SoundStarted
from ritmelli.features.pairing.state import HomeUrlChanged
from ritmelli.features.queue.state import QueueState
from ritmelli.features.session.state import SessionState
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.ops.pedal import with_pedal
from ritmelli.features.voice.state import Pedal, VoiceSoundStarted, VoiceState
from ritmelli.features.window.state import WindowState
from ritmelli.health import ends, shelf_gone
from ritmelli.health import watch as health
from ritmelli.kernel import Constant, Effect, Event, Role
from ritmelli.kernel.command import Registry
from ritmelli.kernel.effect import Executor, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine import setup_choice, single_instance
from ritmelli.machine.aftermath import start as aftermath
from ritmelli.machine.build import build
from ritmelli.machine.installed import VOICES
from ritmelli.machine.single_instance import INSTANCE
from ritmelli.machine.watch import start as stall_watch
from ritmelli.ports.analysis import run as analysis
from ritmelli.ports.graphics import run as graphics
from ritmelli.ports.invite.run import RELAY
from ritmelli.ports.network.run import HomeAdapter, home_adapters
from ritmelli.ports.session import run as session
from ritmelli.ports.sound_device import start as sound
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.voice_changer import run as voice_changer
from ritmelli.ports.voice_changer import voice_manifest
from ritmelli.ports.voice_changer.voice_manifest import VoiceManifest
from ritmelli.ports.window import run as window
from ritmelli.reports import consent
from ritmelli.reports import start as reports
from ritmelli.reports.installation import Installation
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.sender import Sender
from ritmelli.sources import children
from ritmelli.sources.run import download_into
from ritmelli.storage import disk, start
from ritmelli.storage.legacy import folder
from ritmelli.storage.shelf import run as shelf
from ritmelli.transports import late_page
from ritmelli.transports.http_local import app
from ritmelli.transports.phone import CameBy, by_address, noted, online
from ritmelli.transports.run_journal import run_journal
from ritmelli.transports.run_log import logged
from ritmelli.transports.screen import PAGE, ui_folder

UNKNOWN = 2
PORT = 8799
HOST = "127.0.0.1"
RUN = ("ritmelli.ports", "ritmelli.storage", "ritmelli.sources", "ritmelli.audio")
MEMORY: tuple[str, ...] = ()
HOME_EVERY = 3.0
REPLY_WAIT = Constant(
    0.1,
    "s",
    why="A reply that is ready is written within it as the app closes. aiohttp waits it"
    " twice for a request that still waits for its answer, and then cuts it.",
)


class Served(NamedTuple):
    port: int
    hosts: set[str]
    came_by: CameBy
    runner: web.AppRunner
    loop: asyncio.AbstractEventLoop
    close: Callable[[], None]
    post: Callable[[Event], None]


class Home(NamedTuple):
    address: str
    fell: Callable[[], bool]
    close: Callable[[], Awaitable[None]]


def mixed_executors() -> dict[type[Effect], Executor]:
    return {**executors("mock", MEMORY), **executors("run", RUN)}


def sound_setup(devices: DevicesState, data_folder: Path, /) -> SoundSetup:
    if getattr(sys, "frozen", False):
        shipped = Path(sys.executable).parent / "_internal"
        ffmpeg, abi = shipped / "bin" / "ffmpeg.exe", shipped / "microfone"
        model = shipped / "models" / "downbeat.onnx"
        downbeat = model if model.exists() else None
    else:
        ffmpeg = Path(shutil.which("ffmpeg") or "ffmpeg")
        abi = Path(__file__).parents[3] / "filter" / "abi"
        downbeat = None
    return SoundSetup(
        devices.chosen_mic,
        devices.chosen_headphones or None,
        ffmpeg,
        abi / "ring.layout.json",
        data_folder / "logs" / "m1.jsonl",
        downbeat,
        data_folder / "logs" / "passagens",
    )


def voices_folder() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent / VOICES
    return Path(__file__).parents[3] / VOICES


def pedal_of(manifest: VoiceManifest, voices: Path, /) -> Pedal | None:
    blocker = None
    if not graphics.cards():
        diagnostics.reason("voice.pedal_off_no_card")
        blocker = "no graphics card for DirectML"
    elif lacking := voice_manifest.missing(manifest, voices):
        diagnostics.reason("voice.pedal_off_files", missing=len(lacking))
        blocker = (
            f"{len(lacking)} of the voice files missing or of another size"
            f" in {voices}, the first {lacking[0]}"
        )
    if blocker is not None:
        print(f"voice changer pedal off: {blocker}", file=sys.stderr)
        return None
    return Pedal(tuple(voice.id for voice in manifest.voices))


def offered(voice: VoiceState, layout: Path, /) -> VoiceState:
    manifest, voices = voice_manifest.shipped(), voices_folder()
    pedal = pedal_of(manifest, voices)
    if pedal is None:
        return replace(voice, effects=options())
    voice_changer.prepare(*voice_manifest.folders(manifest, voices), layout)
    chosen = voice.pedal_voice if voice.pedal_voice in pedal.voices else pedal.voices[0]
    return replace(
        voice,
        effects=with_pedal(latency_ms),
        pedal=pedal,
        pedal_voice=chosen,
        speaker_hz=hz_or_none(voice.speaker_hz),
    )


async def _opened(runner: web.AppRunner, port: int, /) -> int:
    await runner.setup()
    site = web.TCPSite(runner, HOST, port)
    await site.start()
    return site.port


async def _closed(runner: web.AppRunner, closing: asyncio.Future[None], /) -> None:
    await closing
    asyncio.get_running_loop().set_exception_handler(late_page.heard)
    await runner.cleanup()


def remote_token(data_folder: Path, /) -> str:
    token = secrets.token_urlsafe(32)
    try:
        disk.write_bytes(data_folder / "remote-token", token.encode())
    except OSError as error:
        print(
            "remote token not saved, no other program gets in as a remote"
            f" until the next start: {error}",
            file=sys.stderr,
        )
    return token


def app_version() -> str:
    """The version a session says this app has. A file of the build that cannot be read
    does not stop the start: the journal already has that fault."""
    try:
        built = build()
    except (OSError, ValueError):
        return "unknown"
    return built.version if built else "source"


def keeper_of(
    registry: Registry, data_folder: Path, /
) -> tuple[Keeper, SoundSetup, Sender | None]:
    """Starts the sources, and gives the keeper with the state the app opens with, the
    setup of the sound and what sends the reports, if anything does."""
    loaded, notes = start.load(registry.slices, data_folder)
    shelf_gone.check(loaded[LibraryState], data_folder)
    shown, reports_folder = consent.text(ui_folder()), data_folder / "reports"
    installation = Installation(reports_folder)
    loaded = loaded.put(
        consent.started(
            loaded[TelemetryState],
            setup_choice.refusal(),
            None if app_version() == "source" else shown,
            installation.since,
        )
    )
    for note in notes:
        print(note, file=sys.stderr)
    download_into(data_folder / folder.LIBRARY)
    try:
        children.warm("youtube")
    except OSError as error:
        print(
            "YouTube not warmed up, the first search or song opens its process:"
            f" {error}",
            file=sys.stderr,
        )
    seeded = replace(loaded[QueueState], seed=secrets.randbits(63))
    setup = sound_setup(loaded[DevicesState], data_folder)
    voiced = offered(loaded[VoiceState], setup.layout)
    keeper = Keeper(
        ends.heard(boxed(registry)),
        railed(mixed_executors()),
        loaded.put(seeded).put(voiced),
    )
    return keeper, setup, reports.ready(keeper, installation, shown, reports_folder)


def runner_of(
    contract: dict[str, Any], keeper: Keeper, token: str, hosts: set[str], /
) -> tuple[web.AppRunner, CameBy]:
    """The server of the app, and the hosts by which the phones come to it."""
    role_of, came_by = noted(keeper, by_address(keeper, token))
    made = app(keeper, contract, role_of, hosts, online(keeper))
    return web.AppRunner(made, shutdown_timeout=REPLY_WAIT), came_by


def post_sound_started(keeper: Keeper, /) -> None:
    keeper.post(SoundStarted())
    keeper.post(VoiceSoundStarted())
    print(
        "sound started at music level",
        keeper.snapshot().state[MixState].volume,
        flush=True,
    )


def post_downloads_left(keeper: Keeper, /) -> None:
    """The downloads that the last runs did not end go on, once the disk has this start
    in their count. An app that does not open asks for none, so this comes after the
    port and the sound, which can fail."""
    left = shelf.left()
    if not left:
        return
    counted = True
    try:
        shelf.count_start(keeper.snapshot().state[LibraryState].shelf)
    except OSError as error:
        counted = False
        print(
            f"downloads left wait for the next start, this one is not counted: {error}",
            file=sys.stderr,
        )
    keeper.post(DownloadsLeft(left, counted))


def close_readers(stop_sound: Callable[[], None], /) -> None:
    """The deletions end once nothing of the app reads the files of the library. On
    Windows the ffmpeg of an analysis still has its file open for some milliseconds
    after the kill, so the closing of the app begins with it."""
    stop_sound()
    children.close()
    shelf.end_deletions()


def served(port: int, invite: str | None = None, /) -> Served:
    registry, contract = registry_with_contract()
    data_folder = folder.found(folder.base())
    token = remote_token(data_folder)
    keeper, setup, sender = keeper_of(registry, data_folder)
    hosts: set[str] = set()
    runner, came_by = runner_of(contract, keeper, token, hosts)
    loop = asyncio.new_event_loop()
    given = loop.run_until_complete(_opened(runner, port))
    hosts.update({f"{HOST}:{given}", f"localhost:{given}"})
    closing: asyncio.Future[None] = loop.create_future()
    thread = threading.Thread(
        target=loop.run_until_complete, args=(_closed(runner, closing),), daemon=True
    )
    stop_sound = sound.start(keeper.post, setup)
    post_sound_started(keeper)
    post_downloads_left(keeper)
    session.prepare(
        session.Setup(RELAY, app_version(), given, token, str(setup.layout.parent)),
        lambda: keeper.snapshot().state[SessionState].ready,
    )
    keeper.start()
    gc.freeze()
    stop_aftermath = aftermath.start(data_folder)
    stop_health = health.start(keeper.snapshot, meter, data_folder)
    stop_reports = reports.start(keeper, sender)
    keeper.post(CoversDue())
    if invite is not None:
        keeper.submit("offer_session", {"invite": invite}, Role.PC, "")
    thread.start()
    stop_stall_watch = stall_watch.start(loop)

    def close() -> None:
        analysis.close()
        session.stop()
        if not keeper.snapshot().state[WindowState].closing:
            keeper.submit("shutdown", {}, Role.PC, "").result()
        loop.call_soon_threadsafe(closing.set_result, None)
        thread.join()
        keeper.stop()
        loop.close()
        stop_stall_watch()
        stop_reports()
        stop_health()
        stop_aftermath()
        voice_changer.stop()
        close_readers(stop_sound)

    return Served(given, hosts, came_by, runner, loop, close, keeper.post)


def routed_address() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith(("127.", "169.254.")) else address


def homes(adapters: Sequence[HomeAdapter], /) -> list[HomeAdapter]:
    """The ones that can have a site while the default route leaves by something else:
    a real card with a gateway, and an address that no other adapter has."""
    return [e for e in adapters if e.hardware and e.gateway and not e.shared]


def home_address(
    adapters: Sequence[HomeAdapter], last: HomeAdapter | None, /
) -> str | None:
    """The address the default route leaves by. When adapters has it on no real card and
    on none with a gateway, as with a VPN or a public address, the one of homes that was
    the last to be chosen and opened, or else the one of the lowest metric, if any."""
    routed = routed_address()
    by_route = [each for each in adapters if each.address == routed]
    found = homes(adapters)
    if routed is None or not found or any(e.hardware or e.gateway for e in by_route):
        return routed
    before = last and last[:3]
    return min(found, key=lambda each: (each[:3] != before, each.metric)).address


async def home_site(runner: web.AppRunner, address: str, port: int, /) -> Home:
    listening = socket.create_server((address, port))
    site = web.SockSite(runner, listening)
    try:
        await site.start()
    except Exception:
        listening.close()
        await site.stop()
        raise
    return Home(address, lambda: listening.fileno() == -1, site.stop)


class HomeSites:
    """The sites open on the network: the one of the chosen address and, beside it, at
    most one that was the chosen one before. That one stays while a phone that came by
    it is paired and each look finds, in homes, the network by which the phone came."""

    def __init__(self, running: Served, /) -> None:
        self._running = running
        self._networks: set[tuple[str, int, str | None]] = set()
        self._eligible: list[str] = []
        self._refused: set[str] = set()
        self.open: dict[str, Home] = {}

    def _host(self, address: str, /) -> str:
        return f"{address}:{self._running.port}"

    def _kept(
        self, chosen: str | None, adapters: Sequence[HomeAdapter], /
    ) -> list[str]:
        networks = {(e.address, e.adapter, e.gateway) for e in homes(adapters)}
        stayed = {self._host(address) for address, *_ in networks & self._networks}
        self._networks = networks
        came = self._running.came_by(stayed)
        left = [each for each in self._eligible if each != chosen]
        return [each for each in left if self._host(each) in came][:1]

    async def _opened(self, address: str, /) -> bool:
        try:
            home = await home_site(self._running.runner, address, self._running.port)
        except OSError as error:
            if address not in self._refused:
                print(
                    f"home network: no site on {self._host(address)}: {error}",
                    file=sys.stderr,
                )
            return False
        self.open[address] = home
        self._running.hosts.add(self._host(address))
        return True

    async def follow(
        self, chosen: str | None, adapters: Sequence[HomeAdapter], /
    ) -> None:
        kept = self._kept(chosen, adapters)
        wanted = [chosen, *kept] if chosen else kept
        for home in list(self.open.values()):
            if home.fell() or home.address not in wanted:
                await home.close()
                self._running.hosts.discard(self._host(home.address))
                del self.open[home.address]
        due = [each for each in wanted if each not in self.open]
        try:
            self._refused = {each for each in due if not await self._opened(each)}
        finally:
            self._eligible = [
                each for each in wanted if each in self.open or each in self._eligible
            ]


async def at_home(running: Served, /) -> None:
    sites = HomeSites(running)
    last: HomeAdapter | None = None
    broke = False
    url: str | None = None
    while True:
        try:
            adapters = home_adapters()
            address = home_address(adapters, last)
            try:
                await sites.follow(address, adapters)
            finally:
                hosted = address if address in sites.open else None
                here = (each for each in homes(adapters) if each.address == hosted)
                last = next(here, last)
                now = hosted and f"http://{hosted}:{running.port}{PAGE}"
                if now != url:
                    url = now
                    running.post(
                        HomeUrlChanged(url, socket.gethostname() if url else None)
                    )
            broke = False
        except Exception:
            if not broke:
                logging.getLogger("home").exception(
                    "home network: failed, trying again"
                )
            broke = True
        await sleep(HOME_EVERY)


def main(args: Sequence[str]) -> int:
    if args:
        print("--run takes no argument", file=sys.stderr)
        return UNKNOWN
    return opened(None)


def opened(invite: str | None, /) -> int:
    if single_instance.claim(INSTANCE) is None:
        taken = invite is None or single_instance.offer(PORT, invite, INSTANCE)
        if taken and not single_instance.bring_forward(PORT):
            if single_instance.claim(INSTANCE) is None:
                webbrowser.open(f"http://{HOST}:{PORT}{PAGE}")
            else:
                taken = None
        if taken is not None:
            return 0
    data_folder = folder.found(folder.base())
    if sys.__stdout__ is None:
        logged(data_folder / "logs")
    with run_journal(data_folder):
        _shown_until_closed(data_folder, invite)
    return 0


@uncaught.heard()
def _shown_until_closed(data_folder: Path, invite: str | None, /) -> None:
    print(
        "in memory:",
        ", ".join(name.rpartition(".")[2] for name in MEMORY),
        flush=True,
    )
    running = served(PORT, invite)
    watch = asyncio.run_coroutine_threadsafe(at_home(running), running.loop)
    try:
        page = f"http://{HOST}:{running.port}{PAGE}"
        window.show(page, "Ritmelli", data_folder, running.post)
    finally:
        watch.cancel()
        running.close()
