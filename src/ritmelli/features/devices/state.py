from dataclasses import dataclass

from ritmelli.kernel import Role, shown, slice_, unseen


@dataclass(frozen=True)
class FilterStatus:
    ring: bool
    readers: int
    headroom_min_ms: float | None
    dry_outs: int
    lap_max_ms: float
    preparing: str | None
    effect_in_filter: bool


@slice_
@dataclass(frozen=True)
class DevicesState:
    chosen_mic: str = shown("default", to={Role.PHONE})
    chosen_headphones: str = shown("default", to={Role.PHONE})
    active_mic: str | None = shown(None, to={Role.PHONE})
    active_headphones: str | None = shown(None, to={Role.PHONE})
    filter: FilterStatus | None = shown(None, to={Role.PHONE})
    inputs: tuple[str, ...] = shown((), to={Role.PHONE})
    outputs: tuple[str, ...] = shown((), to={Role.PHONE})
    default_input: str | None = shown(None, to={Role.PHONE})
    default_output: str | None = shown(None, to={Role.PHONE})
    reader_lost: bool = False
    reader_reopens: int = 0
    list_read: bool = False
    list_reopens: int = 0
    mic_setup_for: tuple[str, ...] = unseen(())
    mics_waiting: tuple[str, ...] = unseen(())
    silent_checked: bool = False
    silent_warned: tuple[str, ...] = ()
    choosing: str | None = None
