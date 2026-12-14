from dataclasses import dataclass

from ritmelli.kernel import Event, Role, shown, slice_


@dataclass(frozen=True)
class Phone:
    id: str
    name: str
    since: str
    seen: str
    key_hash: str


@slice_
@dataclass(frozen=True)
class PairingState:
    phones: tuple[Phone, ...] = ()
    code: str | None = None
    burned: bool = False
    home_url: str | None = None
    pc_name: str | None = shown(None, to={Role.PUBLIC})
    misses: int = 0
    online: tuple[str, ...] = ()


@dataclass(frozen=True)
class PhoneSeen(Event, feature="pairing"):
    id: str
    at: str


@dataclass(frozen=True)
class PhoneOnline(Event, feature="pairing"):
    id: str
    on: bool


@dataclass(frozen=True)
class HomeUrlChanged(Event, feature="pairing"):
    url: str | None
    name: str | None
