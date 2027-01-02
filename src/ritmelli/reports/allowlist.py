"""What a report may take from the journal, by name. A field, a place, a step or a
number that is neither listed here nor declared by the app stays on the PC, and
`left_out` counts it. A code takes the first row of NUMBERS it fits."""

import re
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from fnmatch import fnmatchcase
from functools import cache
from typing import Any, Literal, NamedTuple, get_args, get_origin, get_type_hints

from ritmelli.diagnostics.outside import CODE
from ritmelli.kernel import Command, Effect, Role
from ritmelli.kernel.codec import Json
from ritmelli.machine.modules import public_name
from ritmelli.reports.outline import registry_with_contract
from ritmelli.reports.trace import OTHER

type Raw = dict[str, Any]
type Rules = Mapping[str, Callable[[Any], object]]
type Run = dict[str, tuple[int, Raw]]

KINDS = ("reason", "health", "stall", "child", "fault", "crash")
PROCESSES = (
    "app source analysis voice_changer ffmpeg deno updater mic_setup mic_check screen"
    " page filter system session"
).split()
PLACES = (
    "main build home native lap asyncio aiohttp.server source analyze voice-changer load"
    " convert feeder.open feeder.read feeder.swap feeder.quick_sound waveform planner"
    " open_devices check_devices devices_at_start watch downbeat check round mic_setup"
    " mic_check window.started window.page_failed window.closed"
    " resolve channel search songs similar album_track download"
    " warm pc.error pc.rejection pc.load pc.ready phone.error phone.rejection phone.load"
    " phone.ready public.error public.rejection public.load public.ready health"
    " concurrent.futures pywebview Timer run-log ritmelli-sound ritmelli-feeder-0"
    " ritmelli-feeder-1 ritmelli-pump ritmelli-waveform ritmelli-planner _drain look"
    " hear tell expire setup keep close run_until_complete <lambda> _ask_channel"
    " _check_apart _copy _decode _expire _reserve _tell aftermath.updater stall-watch"
    " aftermath"
    " aftermath.filter_log"
    " aftermath.filter_state"
    " aftermath.bookmarks"
    " aftermath.crashes"
    " aftermath.updater_failing"
    " aftermath.updater_silent"
    " ritmelli-reports"
    " aftermath.mic_setup"
    " aftermath.setup_log"
    " build write _let_go listen _convert_all journal"
).split()
VERSION = re.compile(r"[0-9.]+")
DEBUG_ID = re.compile(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}-[0-9a-f]+")
MODULE: Rules = {"version": VERSION.fullmatch, "debug_id": DEBUG_ID.fullmatch}
NUMBERS = {
    "fault": "errno winerror http exit verify_code",
    "child.ffmpeg": "exit seconds late http frames streaming frozen measures_loudness measures_duration draws_waveform",
    "child.page": "exit seconds late renderer gpu unresponsive",
    "child.*": "exit seconds late",
    "crash.other": "exception",
    "crash.*": "exception offset size",
    "stall.*": "seconds over lasted_seconds",
    "app.*": "lasted_seconds",
    "command.timed_out": "waited_seconds",
    "voice.pedal_off_files": "missing",
    "reports.refused": "http",
    "playback.no_waveform": "played_seconds streaming kept kept_under_stream drawn_streams drawn_files",
    "playback.stuck_loading": "shelf youtube recommended sent_to_sound saving saved over lasted_seconds",
    "playback.silent_midway playback.sounds_while_*": "shelf youtube at_seconds repeat over",
    "playback.gave_up queue.stopped": "queued offline",
    "queue.stream_again queue.ended_early transition.ended_early": "shelf youtube retries at_seconds lost_most queued",
    "transition.*": "ready_seconds ready_whole near_end",
    "sound.dried": "lap_seconds readers in_a_transition over more",
    "youtube.attested youtube.attest_*": "took_seconds",
    "youtube.similar_* youtube.songs_* youtube.channel_* youtube.warm_*": "recovered yt_dlp",
    "youtube.stream_* youtube.download_*": "fast attested times tries fast_off recovered yt_dlp",
    "source.* standby.*": "attempt recommended recovered",
    "health.watching": "rules",
    "devices.filter_unread devices.filter_absent": "reopens read_before setup_asked over lasted_seconds",
    "voice.effect_not_taken": "readers turning_off over lasted_seconds",
    "library.opened library.shelf_gone": "shown here other missing unread old_folder",
    "mic_setup.*": "by_task microphones exit",
    "setup.*": "exit",
    "updater.*": "days setups_failed",
    "filter.installed": "microphones with_filter with_vendor_efx with_vendor_mfx hosts",
    "filter.*": "count winerror",
}
STEP_FIELDS = (
    "autoplay.on auto_level.on monitor.on mute.on voice_monitor.on repeat.on shuffle.on"
    " maximize_window.on telemetry.on clear.keep_similar enqueue.next previous.track"
    " play.resume play.repeat play.on_top request.mode request.another volume.step"
    " waveform.layout Resolve.similar LoadDeck.streaming LoadDeck.repeat"
).split()
READ_ELSEWHERE = frozenset(
    "kind at up opens more fault type causes frames threads numbers fields module"
    " version debug_id".split()
)
MOST_STEPS = 30


def rounded(seconds: float, /) -> float:
    return round(seconds, 2) if seconds < 30 else seconds // 10 * 10


def ago(seconds: float, /) -> float:
    return next((band for band in (600, 120, 30) if seconds >= band), seconds)


def _is_number(value: object, /) -> bool:
    return isinstance(value, int | float)


@cache
def _declared() -> tuple[Mapping[str, type], Rules, Rules]:
    registry, contract = registry_with_contract()
    events = {event.__name__: event for _, event in registry.reactions}
    effects = {effect.__name__: effect for effect in Effect.__subclasses__()}
    kinds = {**registry.commands, **events, **effects}
    record: Rules = {
        "process": {*PROCESSES}.__contains__,
        "where": {*PLACES, *kinds}.__contains__,
        "code": CODE.fullmatch,
    }
    step: Rules = {
        "ago": _is_number,
        "name": {"?", *kinds}.__contains__,
        "of": {feature for feature, _ in registry.reactions}.__contains__,
        "role": {role.value for role in Role}.__contains__,
        "result": {"ok", "defect", *contract["messages"]}.__contains__,
        "ms": _is_number,
    }
    return kinds, record, step


def _values(hint: Any, /) -> tuple[object, ...]:
    if hint is bool:
        return (True, False)
    if get_origin(hint) is Literal:
        return get_args(hint)
    return tuple(value for each in get_args(hint) for value in _values(each))


@cache
def _fields_of(step: str, /) -> Rules:
    pairs = [each.split(".") for each in STEP_FIELDS]
    hints = get_type_hints(_declared()[0].get(step, object))
    return {
        field: _values(hints.get(field, bool)).__contains__
        for name, field in pairs
        if name == step
    }


def make_tables() -> None:
    """Called before the sound: beside it, the first report would take too long."""
    for name in _declared()[0]:
        _fields_of(name)
    _numbers("", {})


def _only(given: Json, rules: Rules, /) -> tuple[Raw, int]:
    if not isinstance(given, dict):
        return {}, 1
    kept = {n: value for n, value in given.items() if n in rules and rules[n](value)}
    return kept, len(given) - len(kept)


def _told(raw: Raw, rules: Rules, /) -> tuple[Raw, int]:
    own = {name: value for name, value in raw.items() if name not in READ_ELSEWHERE}
    return _only(own, rules)


def _numbers(code: str, given: Json, /) -> tuple[Raw, int]:
    rows = (
        row
        for codes, row in NUMBERS.items()
        if any(fnmatchcase(code, each) for each in codes.split())
    )
    kept, left_out = _only(given, dict.fromkeys(next(rows, "").split(), _is_number))
    seconds = {n: rounded(value) for n, value in kept.items() if n.endswith("seconds")}
    return kept | seconds, left_out


def _module(raw: Raw, /) -> tuple[Raw, int]:
    """The module of a crash, in one field: a report has a version of its own. One that
    is not public goes as `other` alone, since its version and its debug id tell what
    program it is as well as its name does."""
    given = {field: raw[field] for field in MODULE if field in raw}
    name = public_name(raw["module"])
    if name is None:
        return {"name": OTHER}, len(given) + (raw["module"] != OTHER)
    kept, left_out = _only(given, MODULE)
    return {"name": name, **kept}, left_out


def _step(raw: Raw, /) -> tuple[Raw, int]:
    step, left_out = _told(raw, _declared()[2])
    fields, unlisted = _only(raw.get("fields", {}), _fields_of(raw["name"]))
    if fields:
        step["fields"] = fields
    if "ago" in step:
        step["ago"] = ago(step["ago"])
    return step, left_out + unlisted


def _one(runs: Iterable[Run], /) -> Run:
    one: Run = {}
    for alike, (times, step) in (each for run in runs for each in run.items()):
        before, _ = one.pop(alike, (0, step))
        one[alike] = before + times, step
    return one


class Kept[F](NamedTuple):
    """What the allowlist lets out, and how many fields it left on the PC. The stack of
    a fault or of a stall is not here. A step may bring `ago`, the seconds since it
    ran. Equal steps of a run become one, the newest, before the last ones are chosen. A
    command opens a run, and so does an event that the run does not hold, or that came
    since the last command with another event after it. When the last command comes
    again, all since it first came is one run: a drag, with what each move set off."""

    fields: F
    left_out: int

    @staticmethod
    def of_record(raw: Raw, /) -> "Kept[Raw]":
        kind = raw["kind"]
        fault: Json = raw.get("fault")
        if kind not in KINDS:
            return Kept({}, len(raw))
        about = {**raw, **fault} if isinstance(fault, dict) else raw
        told, left_out = _told(about, _declared()[1])
        code = told.get("code", kind)
        if kind == "child":
            code = f"child.{told.get('process')}"
        if kind == "crash":
            told["module"], unnamed = _module(raw)
            left_out += unnamed
            code = f"crash.{told['module']['name']}"
        numbers, unlisted = _numbers(code, about.get("numbers", {}))
        return Kept({"kind": kind, **told, "numbers": numbers}, left_out + unlisted)

    @staticmethod
    def of_steps(raws: Iterable[Raw], /) -> "Kept[list[Raw]]":
        read = [(raw["name"], *_step(raw)) for raw in raws]
        runs: list[Run] = [{}]
        first: dict[str, int] = {}
        seen: list[str] = []
        for name, step, _ in read:
            alike = repr(step | dict.fromkeys(("ago", "ms")))
            kind = _declared()[0].get(name, Command)
            if issubclass(kind, Command):
                first, seen = {alike: first.get(alike, len(runs))}, []
            stays = issubclass(kind, Effect)
            if not stays:
                stays = alike in runs[-1] and alike not in seen[:-1]
                seen = [*filter(alike.__ne__, seen), alike]
            at = first.get(alike, len(runs) - 1 if stays else len(runs))
            runs[at:] = [_one([*runs[at:], {alike: (1, step)}])]
        steps = [
            step | {"times": times} if times > 1 else step
            for run in runs
            for times, step in run.values()
        ]
        return Kept(steps[-MOST_STEPS:], sum(left_out for *_, left_out in read))

    @staticmethod
    def of_counted(counted: Mapping[str, tuple[int, Raw]], /) -> "Kept[dict[str, Raw]]":
        fields: dict[str, Raw] = {}
        left_out = 0
        for code, (times, given) in counted.items():
            if CODE.fullmatch(code):
                numbers, unlisted = _numbers(code, given)
                fields[code] = {"times": times, "numbers": numbers}
                left_out += unlisted
            else:
                left_out += 1
        return Kept(fields, left_out)

    @staticmethod
    def hour(at: str, /) -> str:
        return datetime.fromisoformat(at).strftime("%Y-%m-%dT%H:00Z")
