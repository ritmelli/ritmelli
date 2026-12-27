from dataclasses import dataclass, field

from ritmelli.kernel import Effect, Event


@dataclass(frozen=True)
class OpenDevices(Effect):
    """The sound opens the microphone and the headphones by name, default for the one
    Windows uses. None for the headphones is no headphones."""

    mic: str
    headphones: str | None
    lane: str | None = field(default="devices.open", kw_only=True)


@dataclass(frozen=True)
class DevicesOpened(Event):
    """The names of the devices that opened."""

    of: OpenDevices
    mic: str
    headphones: str | None


@dataclass(frozen=True)
class DevicesFailed(Event):
    """The devices in `of` did not open, and `reason` says why."""

    of: OpenDevices
    reason: str


@dataclass(frozen=True)
class DevicesOpenedAtStart(Event, feature="devices"):
    mic: str
    headphones: str | None


@dataclass(frozen=True)
class DevicesNotOpened(Event, feature="devices"):
    """The sound started with no device open, and runs on no device until an
    OpenDevices opens them."""

    reason: str


@dataclass(frozen=True)
class DeviceListChanged(Event, feature="devices"):
    """The devices Windows has connected now, and its defaults: the first list read,
    then each list that differs from the one before."""

    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    default_input: str | None
    default_output: str | None


@dataclass(frozen=True)
class MicChecked(Event, feature="devices"):
    mic: str
    filtered: bool


@dataclass(frozen=True)
class RunMicSetup(Effect):
    mic: str


@dataclass(frozen=True)
class MicSetupEnded(Event):
    of: RunMicSetup
    error: str | None


@dataclass(frozen=True)
class CheckDevices(Effect):
    only_recorded: bool


@dataclass(frozen=True)
class DevicesChecked(Event):
    of: CheckDevices
    silent: tuple[str, ...]
