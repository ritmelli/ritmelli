import re
from typing import Any

from ritmelli.reports.allowlist import Kept, ago, rounded
from ritmelli.reports.crash_event_test import CODE, CRASH, DEBUG_ID

type Raw = dict[str, Any]

SECRETS = (
    "Nome Secreto|busca secreta|https://youtu.be/dQw4w9WgXcQ|dQw4w9WgXcQ|fulano"
    r"|Microfone Secreto (USB)|C:\Users\fulano\Music\Nome Secreto.m4a|tok_segredo"
    "|library.downloaded Nome Secreto"
).split("|")
ONE_NUMBER_OF_EACH = (
    "fault=errno child.source=late child.ffmpeg=frames child.page=gpu stall.box=over"
    " app.slept=lasted_seconds command.timed_out=waited_seconds reports.refused=http"
    " voice.pedal_off_files=missing playback.no_waveform=kept_under_stream"
    " playback.stuck_loading=sent_to_sound playback.silent_midway=at_seconds"
    " playback.sounds_while_paused=repeat playback.gave_up=offline queue.stopped=queued"
    " queue.stream_again=retries queue.ended_early=lost_most sound.dried=lap_seconds"
    " transition.ended_early=queued transition.no_beat_short_start=near_end"
    " youtube.attested=took_seconds"
    " youtube.attest_no_edge=took_seconds youtube.similar_bot=yt_dlp"
    " youtube.songs_limit=recovered youtube.channel_video=yt_dlp"
    " youtube.warm_other=recovered youtube.stream_bot=fast_off"
    " youtube.download_bot=tries source.resolve_late=attempt standby.gone=recommended"
    " health.watching=rules devices.filter_unread=reopens"
    " devices.filter_absent=setup_asked voice.effect_not_taken=turning_off"
    " library.opened=shown library.shelf_gone=old_folder mic_setup.failed=by_task"
    " setup.mic_filter_failed=exit updater.failing=days filter.installed=hosts"
    " filter.no_ring=count"
)
NEVER = "lufs bpm duration_seconds bytes expected".split()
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
    names = (
        "at up process where code module version debug_id job note name of role result"
        " ms ago times"
    )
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
        assert Kept.of_record(planted("start", secret)).fields == {}
        crash = planted("crash", secret)
        after = {"version": f"10.0{secret}", "debug_id": DEBUG_ID + secret}
        ntdll = crash | after | {"module": "ntdll.dll"}
        for raw, name in ((crash, "other"), (ntdll, "ntdll.dll")):
            told = {"kind": "crash", "module": {"name": name}, "numbers": {}}
            assert Kept.of_record(raw).fields == told
        named = [planted("step", secret, name=name) for name in ("mute", "volume")]
        steps = Kept.of_steps([planted("step", secret, fields=secret), *named])
        assert steps.fields == [{}, {"name": "mute"}, {"name": "volume"}]
        counted = Kept.of_counted({secret: (1, {}), "app.up": (2, {"exit": secret})})
        assert counted == ({"app.up": {"times": 2, "numbers": {}}}, 2)


def test_each_code_lets_out_its_own_numbers_and_no_measure_of_a_track() -> None:
    own = dict(re.findall(r"(\S+)=(\S+)", ONE_NUMBER_OF_EACH))
    given = dict.fromkeys([*own.values(), *NEVER], 1.0)
    codes = [*own, "library.downloaded"]
    records = {code: Kept.of_record(recorded(code, given)) for code in codes}
    kept = {code: record.fields["numbers"] for code, record in records.items()}
    assert [code for code, number in own.items() if number not in kept[code]] == []
    assert [code for code, numbers in kept.items() if {*NEVER} & {*numbers}] == []
    length = {"at_seconds", "lasted_seconds"}
    assert [code for code, numbers in kept.items() if length <= {*numbers}] == []
    assert kept["library.downloaded"] == {}
    assert records["library.downloaded"].left_out == len(given)
    counted = Kept.of_counted(dict.fromkeys(codes, (3, given)))
    del kept["fault"]
    assert counted.fields == {c: {"times": 3, "numbers": kept[c]} for c in kept}


def test_a_record_keeps_its_place_and_process_and_counts_what_is_not_listed() -> None:
    numbers = {"errno": 13}
    fault: Raw = {"type": "OSError", "causes": [], "frames": [], "numbers": numbers}
    listed = ("pc.error", "health", "_drain", "ritmelli-waveform", "Timer", "pywebview")
    own = (
        "_expire",
        "skip",
        "DeckStarted",
        "OpenDevices",
        "aftermath",
        "aftermath.bookmarks",
        "aftermath.crashes",
        "aftermath.filter_log",
        "aftermath.filter_state",
        "aftermath.updater",
        "aftermath.updater_silent",
        "stall-watch",
        "window.closed",
        "window.page_failed",
        "window.started",
    )
    for place in (*listed, *own):
        kept = Kept.of_record(journaled("fault", where=place, fault=fault))
        assert kept == ({"kind": "fault", "where": place, "numbers": numbers}, 0)
    child = Kept.of_record(journaled("child", process="deno", numbers="torn"))
    assert child == ({"kind": "child", "process": "deno", "numbers": {}}, 1)
    session = {"kind": "child", "process": "session", "numbers": {"exit": 3}}
    private = {"invite": SECRETS[0], "session_id": 42}
    assert Kept.of_record(session | private) == (session, 2)
    stall = Kept.of_record(journaled("stall", code="stall.box", threads=[], job="Wait"))
    assert stall == ({"kind": "stall", "code": "stall.box", "numbers": {}}, 1)
    assert Kept.of_record({"kind": "start", "pid": 4012}) == ({}, 2)
    build = {"version": "10.0.26300.1", "debug_id": DEBUG_ID}
    whole = CRASH["numbers"]
    crash = journaled("crash", process="app", **build, numbers={**whole, "pid": 4012})
    told = {"kind": "crash", "process": "app"}
    ntdll = {"module": {"name": "ntdll.dll", **build}, "numbers": whole}
    assert Kept.of_record(crash | {"module": "NTDLL.dll"}) == (told | ntdll, 1)
    other = {"module": {"name": "other"}, "numbers": CODE}
    assert Kept.of_record(crash | {"module": "THXAPO.dll"}) == (told | other, 6)
    unnamed = journaled("crash", process="app", module="other", numbers=CODE)
    assert Kept.of_record(unnamed) == (told | other, 0)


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
    ran_all = (*whole, refused, broke, broke, broke, sideways)
    raws = [journaled("step", **each) for each in ran_all]
    thrice = broke | {"times": 3}
    assert Kept.of_steps(raws) == ([*whole, refused, thrice, level], 3)


def test_a_drag_becomes_one_step_before_the_last_ones_are_chosen() -> None:
    before = [{"name": name} for name in ("skip", "previous") * 20]
    for lead, *rest in (
        ("volume", "SetMusicGain", "SaveSettings"),
        ("mic_volume", "SetMicVolume", "MicVolumeRead"),
        ("PhoneSeen", "SavePhones"),
    ):
        late = [*reversed(rest)]
        ran = [(name, i) for i in range(20) for name in (lead, *rest, lead, *late)]
        drag = [{"name": name, "ago": 160 - 5 * i, "ms": i / 10} for name, i in ran]
        newest = {"ago": 30, "ms": 1.9, "times": 40}
        joined = [{"name": name, **newest} for name in (lead, *late)]
        left = before[len(joined) - 30 :]
        assert Kept.of_steps([*before, *drag]).fields == [*left, *joined]
    track = " DeckEnded LoadDeck DeckStarted"
    alone = "PhoneSeen play ? play LoadDeck DeckStarted" + track
    skips = 2 * (" skip LoadDeck DeckStarted" + track) + track
    steps = Kept.of_steps({"name": name} for name in (alone + skips).split()).fields
    told = " ".join(f"{step['name']}{step.get('times', '')}" for step in steps)
    assert told == f"{alone} skip2 DeckStarted3 DeckEnded2 LoadDeck4 DeckStarted{track}"


def test_no_time_that_leaves_measures_a_track() -> None:
    given = {"at_seconds": 47.3, "lasted_seconds": 128.0}
    paused = Kept.of_record(recorded("playback.sounds_while_paused", given))
    assert paused.fields["numbers"] == {"at_seconds": 40}
    child = Kept.of_record(recorded("child.source", {"exit": 137, "seconds": 312.6}))
    assert child.fields["numbers"] == {"exit": 137, "seconds": 310}
    assert [rounded(each) for each in (0.0713, 30.55)] == [0.07, 30]
    bands = {3.2: 3.2, 29: 29, 30.5: 30, 120: 120, 158: 120, 600: 600, 900: 600}
    assert {seconds: ago(seconds) for seconds in bands} == bands
    assert Kept.hour("2026-12-28T14:37:11.204Z") == "2026-12-28T14:00Z"
