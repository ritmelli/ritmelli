import asyncio
import secrets
import time
from collections.abc import Callable
from datetime import UTC, datetime

from aiohttp import web

from ritmelli.features.pairing.ops.hashed import hashed
from ritmelli.features.pairing.state import PairingState, Phone, PhoneOnline, PhoneSeen
from ritmelli.kernel import Constant, Role
from ritmelli.kernel.keeper import Keeper
from ritmelli.transports.http_local import COOKIE, PHONE, REMOTE, Online, RoleOf

SEEN_EVERY = Constant(300, "s", why="Each mark is a new rev that goes to every screen.")
GONE_AFTER = Constant(
    3, "s", why="A page back in view closes its stream and at once opens another."
)

clock = time.monotonic
running_loop = asyncio.get_running_loop

type CameBy = Callable[[set[str]], set[str]]


def by_cookie(keeper: Keeper, /) -> RoleOf:
    due: dict[str, float] = {}

    def seen(request: web.Request, phone: Phone, /) -> None:
        now = clock()
        if request.path.startswith("/api/") and now >= due.get(phone.id, now):
            due[phone.id] = now + SEEN_EVERY
            at = datetime.now(UTC).isoformat(timespec="seconds")
            keeper.post(PhoneSeen(phone.id, at))

    def role_of(request: web.Request, /) -> Role:
        key_hash = hashed(request.cookies.get(COOKIE, ""))
        for phone in keeper.snapshot().state[PairingState].phones:
            if phone.key_hash == key_hash:
                if PHONE not in request:
                    request[PHONE] = phone.id
                    seen(request, phone)
                return Role.PHONE
        return Role.PUBLIC

    return role_of


def by_address(keeper: Keeper, token: str, /) -> RoleOf:
    phone_or_public = by_cookie(keeper)

    def role_of(request: web.Request, /) -> Role:
        if request.remote != "127.0.0.1":
            return phone_or_public(request)
        given = request.headers.get(REMOTE, "")
        if given.isascii() and secrets.compare_digest(given, token):
            return Role.REMOTE
        return Role.PC

    return role_of


def noted(keeper: Keeper, role_of: RoleOf, /) -> tuple[RoleOf, CameBy]:
    """Notes the host by which each phone comes, as its request arrives. A stream left
    open notes nothing more: it can outlast the network it came by."""
    visits: set[tuple[str, str]] = set()

    def role_noted(request: web.Request, /) -> Role:
        arrives = PHONE not in request
        role = role_of(request)
        if arrives and role is Role.PHONE:
            visits.add((request[PHONE], request.host))
        return role

    def came_by(hosts: set[str], /) -> set[str]:
        """The ones by which a phone still paired came. It forgets every other visit."""
        paired = [each.id for each in keeper.snapshot().state[PairingState].phones]
        visits.intersection_update((phone, host) for phone in paired for host in hosts)
        return {host for _, host in visits}

    return role_noted, came_by


def online(keeper: Keeper, /) -> Online:
    streams: dict[str, int] = {}
    going: dict[str, asyncio.TimerHandle] = {}

    def gone(phone: str, /) -> None:
        del streams[phone], going[phone]
        keeper.post(PhoneOnline(phone, False))

    def opened(phone: str | None, /) -> Callable[[], None]:
        if phone is None:
            return lambda: None
        if phone in going:
            going.pop(phone).cancel()
        elif phone not in streams:
            keeper.post(PhoneOnline(phone, True))
        streams[phone] = streams.get(phone, 0) + 1

        def closed() -> None:
            streams[phone] -= 1
            if not streams[phone]:
                going[phone] = running_loop().call_later(GONE_AFTER, gone, phone)

        return closed

    return opened
