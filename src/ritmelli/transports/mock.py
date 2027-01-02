import asyncio
import gc
import json
import secrets
import sys
import warnings
from collections.abc import Sequence
from contextlib import nullcontext
from dataclasses import replace
from functools import cache, partial
from mimetypes import MimeTypes
from pathlib import Path
from typing import Any

from aiohttp import web

import ritmelli.features
from ritmelli.audio import mock as audio_mock
from ritmelli.audio.core.meters import Meter
from ritmelli.audio.voice_changer.latency import latency_ms
from ritmelli.diagnostics.box import boxed, railed
from ritmelli.diagnostics.journal import journal
from ritmelli.features.playback.state import PlaybackState
from ritmelli.features.voice.ops.options import options
from ritmelli.features.voice.ops.pedal import with_pedal
from ritmelli.features.voice.state import VoiceState
from ritmelli.kernel import Rejected, Role, State, message
from ritmelli.kernel.codec import Json, decode
from ritmelli.kernel.command import Registry, discover
from ritmelli.kernel.contract import contract
from ritmelli.kernel.effect import EFFECT_PACKAGES, Effect, Executor, executors
from ritmelli.kernel.keeper import Keeper, UnawaitedEffect
from ritmelli.storage import start
from ritmelli.storage.legacy import folder
from ritmelli.transports.hosted import files
from ritmelli.transports.http_local import REMOTE, app
from ritmelli.transports.mock_link import PageLink
from ritmelli.transports.phone import by_cookie, online
from ritmelli.transports.screen import PAGE, ui_folder

UNKNOWN = 2
HOST = "127.0.0.1"
POLICY = (
    "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:"
)


def _seeded(registry: Registry, file: str, /) -> State:
    kinds = {kind.__module__.split(".")[2]: kind for kind in registry.slices}
    state = State()
    seed: Json = json.loads(Path(file).read_text("utf-8"))
    if not isinstance(seed, dict):
        raise ValueError("it is not a JSON object")
    for feature, fields in seed.items():
        if feature not in kinds:
            raise ValueError(f"no feature named {feature} has a slice")
        if not isinstance(fields, dict):
            raise ValueError(f"{feature}: it is not a JSON object")
        part = decode(kinds[feature], fields)
        if isinstance(part, Rejected):
            said = message("ritmelli.kernel", part.key, **part.params)
            raise ValueError(f"{feature}: {said.text}")
        state = state.put(part)
    return state


def _started(
    registry: Registry, base: str | None, /
) -> tuple[State, dict[type[Effect], Executor]] | None:
    if base is None:
        return State(), executors("mock", EFFECT_PACKAGES)
    data = folder.found(Path(base))
    if folder.is_real(data, folder.base()):
        print(
            f"--data {base}: {data} is or leads into the data folder of this PC,"
            " which --mock never opens",
            file=sys.stderr,
        )
        return None
    loaded, notes = start.load(registry.slices, data)
    for note in notes:
        print(note, file=sys.stderr)
    return loaded, {
        **executors("mock", ("ritmelli.audio", "ritmelli.sources", "ritmelli.ports")),
        **executors("run", ("ritmelli.storage",)),
    }


def _pc_or_remote(token: str, request: web.Request, /) -> Role:
    given = request.headers.get(REMOTE, "").encode()
    return Role.REMOTE if secrets.compare_digest(given, token.encode()) else Role.PC


def _phone(_: web.Request, /) -> Role:
    return Role.PHONE


def _hosted(built: dict[str, Any], /) -> web.Application:
    page = cache(partial(files, built, ui_folder(), "mock", "/link/"))

    async def served(request: web.Request, /) -> web.Response:
        path = request.match_info["path"] or "index.html"
        if path not in page():
            raise web.HTTPNotFound
        kind, _ = MimeTypes().guess_type(path)
        headers = {"Content-Security-Policy": POLICY}
        return web.Response(body=page()[path], content_type=kind, headers=headers)

    made = web.Application()
    made.router.add_get(PAGE + "{path:.*}", served)
    return made


def _meter(keeper: Keeper, /) -> Meter:
    anchor = keeper.snapshot().state[PlaybackState].anchor
    frame, seconds = (0, 0.0) if anchor is None else (anchor.frame, anchor.seconds)
    return audio_mock.meter(frame, seconds)


async def _serve(keeper: Keeper, built: dict[str, Any], /) -> None:
    token = secrets.token_urlsafe(32)
    hosts: set[str] = set()
    ports: dict[str, str] = {}
    runners: list[web.AppRunner] = []
    sampled = partial(_meter, keeper)
    link = PageLink(keeper)
    for name, role_of in (
        (Role.PC.value, partial(_pc_or_remote, token)),
        (Role.PHONE.value, _phone),
        (Role.PUBLIC.value, by_cookie(keeper)),
        ("hosted", None),
    ):
        made = (
            app(keeper, built, role_of, hosts, online(keeper), sampled)
            if role_of
            else _hosted(built)
        )
        link.join(made)
        runner = web.AppRunner(made)
        await runner.setup()
        site = web.TCPSite(runner, HOST, 0)
        await site.start()
        hosts.add(f"{HOST}:{site.port}")
        ports[name] = f"http://{HOST}:{site.port}"
        runners.append(runner)
    ports["link"] = f"{ports[Role.PC.value]}/link"
    print(json.dumps({**ports, "remote": token}), flush=True)
    await asyncio.to_thread(sys.stdin.read)
    for runner in runners:
        await runner.cleanup()
    last_change_told = keeper.submit("", {}, Role.PC, "")
    await asyncio.wrap_future(last_change_told)


def main(args: Sequence[str]) -> int:
    registry = discover(ritmelli.features)
    match list(args):
        case [*rest, "--data", base]:
            pass
        case rest:
            base = None
    match rest:
        case []:
            seeded = State()
        case ["--seed", file]:
            try:
                seeded = _seeded(registry, file)
            except (OSError, ValueError) as error:
                print(f"bad seed: {error}", file=sys.stderr)
                return UNKNOWN
        case _:
            return UNKNOWN
    started = _started(registry, base)
    if started is None:
        return UNKNOWN
    state, run = started
    begun = State({**state.slices, **seeded.slices})
    voice = begun[VoiceState]
    listed = options() if voice.pedal is None else with_pedal(latency_ms)
    keeper = Keeper(
        boxed(registry), railed(run), begun.put(replace(voice, effects=listed))
    )
    logs = None if base is None else folder.found(Path(base)) / "logs"
    with nullcontext() if logs is None else journal(logs, {}):
        keeper.start()
        gc.freeze()
        asyncio.run(_serve(keeper, contract(registry)))
        with warnings.catch_warnings():
            warnings.simplefilter("error", UnawaitedEffect)
            keeper.stop()
    return 0
