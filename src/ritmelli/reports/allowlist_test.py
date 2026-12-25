import re
from typing import Any

from ritmelli.reports.allowlist import Kept, ago, rounded

type Raw = dict[str, Any]

SECRETS = (
    "Nome Secreto|busca secreta|https://youtu.be/dQw4w9WgXcQ|dQw4w9WgXcQ|fulano"
    r"|Microfone Secreto (USB)|C:\Users\fulano\Music\Nome Secreto.m4a|tok_segredo"
).split("|")
WRITTEN = {
    "fault": "errno=13 winerror=5 http=403 exit=70 verify_code=10",
    "child.source": "exit=3221225477 seconds=3.12 late=1",
    "child.ffmpeg": "exit=8 seconds=9.5 late=0 http=403 frames=480 streaming=1 frozen=0 measures_loudness=1 measures_duration=0 draws_waveform=1",
    "child.page": "exit=1 seconds=20 late=0 renderer=1 gpu=0 unresponsive=1",
    "stall.sound": "seconds=10 over=1 lasted_seconds=14",
    "app.slept": "lasted_seconds=25",
    "command.timed_out": "waited_seconds=10.01",
    "voice.pedal_off_files": "missing=3",
    "reports.refused": "http=429",
    "playback.no_waveform": "played_seconds=2 streaming=1 kept=1 kept_under_stream=1 drawn_streams=4 drawn_files=2",
    "playback.stuck_loading": "shelf=0 youtube=1 recommended=1 sent_to_sound=0 saving=1 saved=0 over=1 lasted_seconds=28",
    "playback.silent_midway playback.sounds_while_paused": "shelf=0 youtube=1 repeat=0 at_seconds=12.5 over=1",
    "playback.gave_up queue.stopped": "queued=3 offline=1",
    "queue.stream_again queue.ended_early": "shelf=0 youtube=1 retries=1 lost_most=1 at_seconds=8 queued=5",
    "transition.no_beat_short_start": "ready_seconds=11.3 ready_whole=0 near_end=1",
    "sound.dried": "lap_seconds=0.07 readers=1 in_a_transition=1 over=1 more=7",
    "youtube.attested youtube.attest_no_edge": "took_seconds=4.2",
    "youtube.similar_bot youtube.songs_limit youtube.channel_video youtube.warm_other": "recovered=1 yt_dlp=20261210",
    "youtube.stream_bot youtube.download_bot": "fast=1 attested=0 times=2 tries=3 fast_off=1 recovered=1 yt_dlp=20261210",
    "source.resolve_late standby.gone": "attempt=2 recommended=1 recovered=0",
    "health.watching": "rules=9",
    "devices.filter_unread devices.filter_absent": "reopens=2 read_before=1 over=1 setup_asked=0 lasted_seconds=6.5",
    "voice.effect_not_taken": "readers=1 turning_off=0 over=1 lasted_seconds=8",
    "library.opened library.shelf_gone": "shown=0 here=40 other=2 missing=1 unread=1 old_folder=0",
    "mic_setup.failed": "by_task=1 microphones=2 exit=1",
    "setup.mic_filter_failed": "exit=2",
    "updater.failing": "days=3 setups_failed=2",
    "filter.installed": "microphones=3 with_filter=2 with_vendor_efx=1 with_vendor_mfx=0 hosts=1",
    "filter.no_ring": "count=4 winerror=2",
}
PLACES = (
    "main home native lap asyncio aiohttp.server source analyze voice-changer load"
    " convert feeder.open feeder.read feeder.swap feeder.quick_sound waveform planner"
    " open_devices check_devices devices_at_start watch downbeat check round mic_setup"
    " mic_check window.started resolve channel search songs similar album_track download"
    " warm pc.error pc.rejection pc.load pc.ready phone.error phone.rejection phone.load"
    " phone.ready public.error public.rejection public.load public.ready skip"
    " DeckStarted OpenDevices"
)
PROCESSES = (
    "app source analysis voice_changer ffmpeg deno updater mic_setup mic_check screen"
    " page filter system"
)
SWITCHES = "autoplay auto_level monitor mute voice_monitor repeat shuffle maximize_window telemetry"


def journaled(kind: str, /, **fields: Any) -> Raw:
    at = "2026-12-28T14:03:11.204Z"
    return {"at": at, "up": 812.4, "kind": kind, "opens": True, "more": 29} | fields


def recorded(code: str, numbers: Raw, /) -> Raw:
    kind, _, process = code.partition(".")
    if kind == "fault":
        return journaled(kind, fault={"numbers": numbers})
    if kind == "child":
        return journaled(kind, process=process, numbers=numbers)
    return journaled("health", code=code, numbers=numbers)


def planted(kind: str, secret: str, /, **fields: Any) -> Raw:
    names = "at up process where code module job note name of role result ms ago times"
    inside: Raw = {"exit": secret, "on": secret, "step": secret, secret: True}
    fault = {"type": secret, "causes": [secret], "frames": [secret], "numbers": inside}
    raw = dict.fromkeys(names.split(), secret) | {"threads": [{"name": secret}]}
    raw |= {"kind": kind, "numbers": inside, "fields": inside, "fault": fault}
    return raw | fields


def test_no_field_lets_a_secret_out() -> None:
    for secret in SECRETS:
        for kind in ("reason", "health", "stall", "child", "fault"):
            torn = planted(kind, secret, numbers=secret, fault=secret)
            for raw in (planted(kind, secret), torn):
                assert Kept.of_record(raw).fields == {"kind": kind, "numbers": {}}
        assert Kept.of_record(planted("crash", secret)).fields == {}
        named = [planted("step", secret, name=name) for name in ("mute", "volume")]
        steps = Kept.of_steps([planted("step", secret, fields=secret), *named])
        assert steps.fields == [{}, {"name": "mute"}, {"name": "volume"}]
        counted = Kept.of_counted({secret: (1, {}), "app.up": (2, {"exit": secret})})
        assert counted == ({"app.up": {"times": 2, "numbers": {}}}, 2)


def test_each_code_lets_out_only_its_own_numbers() -> None:
    own = {
        code: {name: float(value) for name, value in re.findall(r"(\w+)=(\S+)", row)}
        for codes, row in WRITTEN.items()
        for code in codes.split()
    }
    every = {name: value for row in own.values() for name, value in row.items()}
    given = {code: every | {"lufs": -14.0, "bytes": 5e6} | own[code] for code in own}
    records = {code: Kept.of_record(recorded(code, given[code])) for code in own}
    assert {code: kept.fields["numbers"] for code, kept in records.items()} == own
    counted = Kept.of_counted({code: (3, numbers) for code, numbers in given.items()})
    codes = own.keys() - {"fault"}
    assert counted.fields == {c: {"times": 3, "numbers": own[c]} for c in codes}


def test_a_record_keeps_its_place_and_process_and_counts_what_is_not_listed() -> None:
    numbers = {"errno": 13}
    fault: Raw = {"type": "OSError", "causes": [], "frames": [], "numbers": numbers}
    for place in PLACES.split():
        kept = Kept.of_record(journaled("fault", where=place, fault=fault))
        assert kept == ({"kind": "fault", "where": place, "numbers": numbers}, 0)
    for process in PROCESSES.split():
        kept = Kept.of_record(journaled("child", process=process, numbers="torn"))
        assert kept == ({"kind": "child", "process": process, "numbers": {}}, 1)
    code, unlisted = "library.downloaded", {"bytes": 5242880, "expected": 5242881}
    reason = Kept.of_record(journaled("reason", code=code, numbers=unlisted))
    assert reason == ({"kind": "reason", "code": code, "numbers": {}}, 2)
    counted = Kept.of_counted({code: (4, unlisted)})
    assert counted == ({code: {"times": 4, "numbers": {}}}, 2)
    stall = Kept.of_record(journaled("stall", code="stall.box", threads=[], job="Wait"))
    assert stall == ({"kind": "stall", "code": "stall.box", "numbers": {}}, 1)
    assert Kept.of_record({"kind": "crash", "module": "micfx.dll"}) == ({}, 2)


def test_a_step_keeps_only_its_listed_fields_and_the_values_they_can_take() -> None:
    given: dict[str, Raw] = {name: {"on": True} for name in SWITCHES.split()} | {
        "clear": {"keep_similar": False},
        "enqueue": {"next": True},
        "previous": {"track": True},
        "play": {"resume": False, "repeat": True, "on_top": False},
        "request": {"mode": "queue", "another": True},
        "volume": {"step": "down"},
        "waveform": {"layout": "phone"},
        "Resolve": {"similar": True},
        "LoadDeck": {"streaming": True, "repeat": False},
    }
    ran = {"role": "phone", "result": "ok", "ms": 3.1}
    whole = [ran | {"name": name, "fields": each} for name, each in given.items()]
    refused = {"name": "?", "result": "kernel.unknown_command"}
    broke = {"name": "PositionRead", "of": "queue", "result": "defect"}
    level = {"name": "volume", "result": "volume.needs_level_or_step"}
    sideways = level | {"fields": {"step": "sideways", "on": True}, "counted": 12}
    raws = [journaled("step", **each) for each in (*whole, refused, broke, sideways)]
    assert Kept.of_steps(raws) == ([*whole, refused, broke, level], 3)


def test_equal_steps_in_a_row_become_one_before_the_last_30_are_chosen() -> None:
    before = [{"name": name, "result": "ok"} for name in ("skip", "previous") * 20]
    drag = [{"name": "volume", "ago": 160 - 3 * i, "ms": i / 10} for i in range(40)]
    one = {"name": "volume", "ago": 30, "ms": 3.9, "times": 40}
    assert Kept.of_steps([*before, *drag]).fields == [*before[-29:], one]


def test_no_time_that_leaves_measures_a_track() -> None:
    given = {"at_seconds": 47.3, "lasted_seconds": 128.0}
    paused = Kept.of_record(recorded("playback.sounds_while_paused", given))
    assert paused.fields["numbers"] == {"at_seconds": 40}
    child = Kept.of_record(recorded("child.source", {"seconds": 312.6}))
    assert child.fields["numbers"] == {"seconds": 310}
    assert [rounded(each) for each in (0.0713, 30.55)] == [0.07, 30]
    bands = {3.2: 3.2, 29: 29, 30.5: 30, 120: 120, 158: 120, 600: 600, 900: 600}
    assert {seconds: ago(seconds) for seconds in bands} == bands
    assert Kept.hour("2026-12-28T14:37:11.204Z") == "2026-12-28T14:00Z"
