import time
from collections.abc import Callable
from datetime import UTC, datetime

from aiohttp import web

from ritmelli.features.pairing.ops.hashed import hashed
from ritmelli.features.pairing.state import PairingState, Phone, PhoneOnline, PhoneSeen
from ritmelli.kernel import Constant, Role
from ritmelli.kernel.keeper import Keeper
from ritmelli.transports.http_local import COOKIE, PHONE, Online, RoleOf

SEEN_EVERY = Constant(300, "s", why="Each mark is a new rev that goes to every screen.")

clock = time.monotonic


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


def by_address(keeper: Keeper, /) -> RoleOf:
    phone_or_public = by_cookie(keeper)

    def role_of(request: web.Request, /) -> Role:
        return Role.PC if request.remote == "127.0.0.1" else phone_or_public(request)

    return role_of


def online(keeper: Keeper, /) -> Online:
    streams: dict[str, int] = {}

    def opened(phone: str | None, /) -> Callable[[], None]:
        if phone is None:
            return lambda: None
        streams[phone] = streams.get(phone, 0) + 1
        if streams[phone] == 1:
            keeper.post(PhoneOnline(phone, True))

        def closed() -> None:
            left = streams.pop(phone) - 1
            if left:
                streams[phone] = left
            else:
                keeper.post(PhoneOnline(phone, False))

        return closed

    return opened
