import asyncio
import gc
import json
import logging
import os
import secrets
import shutil
import socket
import sys
import threading
import time
import webbrowser
from asyncio import sleep
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import replace
from pathlib import Path
from typing import NamedTuple

from aiohttp import web

import ritmelli.features
from ritmelli import diagnostics
from ritmelli.audio import ring
from ritmelli.audio import run as audio
from ritmelli.audio.run import meter
from ritmelli.diagnostics import calls
from ritmelli.audio.voice_changer.latency import latency_ms
from ritmelli.audio.voice_changer.speaker_pitch import hz_or_none
from ritmelli.diagnostics import uncaught
from ritmelli.diagnostics.box import boxed, railed
from ritmelli.diagnostics.journal import journal
from ritmelli.features.devices.state import DevicesState
from ritmelli.features.library.state import CoversDue, LibraryState
from ritmelli.features.mix.state import MixState, SoundStarted
from ritmelli.features.pairing.state import HomeUrlChanged
from ritmelli.features.queue.state import QueueState
from ritmelli.features.telemetry.state import TelemetryState
from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.ops.pedal import with_pedal
from ritmelli.features.voice.state import Pedal, VoiceSoundStarted, VoiceState
from ritmelli.features.window.state import WindowState
from ritmelli.health import shelf_gone
from ritmelli.health import watch as health
from ritmelli.kernel import Effect, Event, Role
from ritmelli.kernel.command import Registry, discover
from ritmelli.kernel.contract import contract
from ritmelli.kernel.effect import Executor, executors
from ritmelli.kernel.keeper import Keeper
from ritmelli.machine import setup_choice, single_instance
from ritmelli.machine.build import build
from ritmelli.machine.installed import VOICES
from ritmelli.machine.watch import start as stall_watch
from ritmelli.ports.graphics import run as graphics
from ritmelli.ports.sound_device import start as sound
from ritmelli.ports.sound_device.start import SoundSetup
from ritmelli.ports.voice_changer import run as voice_changer
from ritmelli.ports.voice_changer import voice_manifest
from ritmelli.ports.voice_changer.voice_manifest import VoiceManifest
from ritmelli.ports.window import run as window
from ritmelli.reports import consent
from ritmelli.reports.installation import Installation
from ritmelli.sources import children
from ritmelli.sources.run import download_into
from ritmelli.storage import disk, start
from ritmelli.storage.legacy import folder
from ritmelli.transports.http_local import app
from ritmelli.transports.phone import by_address, online
from ritmelli.transports.run_log import logged
from ritmelli.transports.screen import PAGE, ui_folder

UNKNOWN = 2
HOLDS = os.environ.get("PROOF_HOLD")
LOOKS: list[float] = []


def told(event: str) -> None:
    """Writes the threads and the frame, on the clock of the journal."""
    if out := os.environ.get("PROOF_OUT"):
        heard = meter()
        said = {
            "event": event,
            "up": time.monotonic() - calls.BEGAN,
            "frame": heard and heard.frame,
            "threads": [each.name for each in threading.enumerate()],
        }
        with open(out, "a", encoding="utf-8") as file:
            file.write(json.dumps(said) + "\n")


def looked():
    """Only the stall watch asks for the meter by this name."""
    LOOKS.append(time.monotonic())
    return meter()


def hold() -> None:
    ring.HOLD.set()
    time.sleep(0.3)
    told("sound held")


def free() -> None:
    told("sound let go")
    ring.HOLD.clear()
    ring.FREE.set()


def held_before_the_watch() -> None:
    if HOLDS:
        audio.meter = looked
    if HOLDS == "still":
        time.sleep(1)
        hold()
        threading.Timer(8, free).start()
    elif HOLDS:
        threading.Timer(20, hold).start()


def let_go_just_after_a_look() -> None:
    """So that no turn comes between this and the stop, and only the last look is left."""
    if HOLDS == "last":
        seen = len(LOOKS)
        while len(LOOKS) == seen:
            time.sleep(0.005)
        free()
        time.sleep(0.1)
        told(f"looks since: {len(LOOKS) - seen - 1}")


PORT = 8799
INSTANCE = r"Local\Ritmelli-8799"
HOST = "127.0.0.1"
RUN = ("ritmelli.ports", "ritmelli.storage", "ritmelli.sources", "ritmelli.audio")
MEMORY: tuple[str, ...] = ()
HOME_EVERY = 3.0


class Served(NamedTuple):
    port: int
    hosts: set[str]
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
    await runner.cleanup()


def remote_token(data_folder: Path, /) -> str:
    token = secrets.token_urlsafe(32)
    try:
        disk.write_bytes(data_folder / "remote-token", token.encode())
    except OSError as error:
        print(
            f"remote token not saved, no remote gets in until the next start: {error}",
            file=sys.stderr,
        )
    return token


def keeper_of(registry: Registry, data_folder: Path, /) -> tuple[Keeper, SoundSetup]:
    """Starts the sources, and gives the keeper with the state the app opens with and
    the setup of the sound."""
    loaded, notes = start.load(registry.slices, data_folder)
    shelf_gone.check(loaded[LibraryState], data_folder)
    loaded = loaded.put(
        consent.started(
            loaded[TelemetryState],
            setup_choice.refusal(),
            consent.text(ui_folder()),
            Installation(data_folder / "reports").since,
        )
    )
    for note in notes:
        print(note, file=sys.stderr)
    download_into(data_folder / folder.LIBRARY)
    children.warm("youtube")
    seeded = replace(loaded[QueueState], seed=secrets.randbits(63))
    setup = sound_setup(loaded[DevicesState], data_folder)
    voiced = offered(loaded[VoiceState], setup.layout)
    keeper = Keeper(
        boxed(registry), railed(mixed_executors()), loaded.put(seeded).put(voiced)
    )
    return keeper, setup


def served(port: int, invite: str | None = None, /) -> Served:
    registry = discover(ritmelli.features)
    data_folder = folder.found(folder.base())
    token = remote_token(data_folder)
    keeper, setup = keeper_of(registry, data_folder)
    hosts: set[str] = set()
    made = app(
        keeper, contract(registry), by_address(keeper, token), hosts, online(keeper)
    )
    runner = web.AppRunner(made, shutdown_timeout=2.0)
    loop = asyncio.new_event_loop()
    given = loop.run_until_complete(_opened(runner, port))
    hosts.update({f"{HOST}:{given}", f"localhost:{given}"})
    closing: asyncio.Future[None] = loop.create_future()
    thread = threading.Thread(
        target=loop.run_until_complete, args=(_closed(runner, closing),), daemon=True
    )
    stop_sound = sound.start(keeper.post, setup)
    keeper.post(SoundStarted())
    keeper.post(VoiceSoundStarted())
    print(
        "sound started at music level",
        keeper.snapshot().state[MixState].volume,
        flush=True,
    )
    keeper.start()
    gc.freeze()
    stop_health = health.start(keeper.snapshot, meter, data_folder)
    keeper.post(CoversDue())
    if invite is not None:
        keeper.submit("offer_session", {"invite": invite}, Role.PC, "")
    thread.start()
    held_before_the_watch()
    told("stall watch starts")
    off = os.environ.get("PROOF_NO_WATCH")
    stop_stall_watch = (lambda: None) if off else stall_watch.start()

    def close() -> None:
        told("close begins")
        if not keeper.snapshot().state[WindowState].closing:
            keeper.submit("shutdown", {}, Role.PC, "").result()
        loop.call_soon_threadsafe(closing.set_result, None)
        thread.join()
        loop.close()
        keeper.stop()
        let_go_just_after_a_look()
        told("keeper stopped")
        stop_stall_watch()
        told("watch stopped")
        ring.FREE.set()
        stop_health()
        voice_changer.stop()
        stop_sound()
        children.close()
        told("closed")

    return Served(given, hosts, runner, loop, close, keeper.post)


def home_address() -> str | None:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("192.0.2.1", 9))
            address = probe.getsockname()[0]
    except OSError:
        return None
    return None if address.startswith(("127.", "169.254.")) else address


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


async def at_home(running: Served, /) -> None:
    home: Home | None = None
    failed = False
    broke = False
    url: str | None = None
    while True:
        try:
            try:
                address = home_address()
                if home and (home.fell() or address != home.address):
                    await home.close()
                    running.hosts.discard(f"{home.address}:{running.port}")
                    home = None
                if home is None and address:
                    try:
                        home = await home_site(running.runner, address, running.port)
                    except OSError as error:
                        if not failed:
                            print(
                                f"home network: no site on {address}:{running.port}: {error}",
                                file=sys.stderr,
                            )
                        failed = True
                    else:
                        failed = False
                        running.hosts.add(f"{address}:{running.port}")
            finally:
                now = home and f"http://{home.address}:{running.port}{PAGE}"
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
            webbrowser.open(f"http://{HOST}:{PORT}{PAGE}")
        if taken is not None:
            return 0
    data_folder = folder.found(folder.base())
    if sys.__stdout__ is None:
        logged(data_folder / "logs")
    built, unread = _built()
    told("before served")
    with journal(data_folder / "logs", built):
        if unread:
            diagnostics.fault(unread, "build")
        _shown_until_closed(data_folder, invite)
    told("main ends")
    return 0


def _built() -> tuple[dict[str, str], Exception | None]:
    """Nothing from the source. The error, when a file of the build cannot be read."""
    try:
        made = build()
    except (OSError, ValueError) as error:
        return {}, error
    return made._asdict() if made else {}, None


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
