import json
import logging
from typing import Any, get_args

import pytest

from ritmelli.ports.session import from_server
from ritmelli.ports.session.effects import EndReason
from ritmelli.ports.session.from_server import CLOSED_AS, FromServer, Refused, Welcome
from ritmelli.ports.session.relay_test import FROM_SERVER, LIMITS, SHARED

MIXED = " -_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ01234567 "
SECRET = "resume-Example_0123456789-abcdefghijklmnopq"
KEPT = "host_left call_ended replaced expired refused stopped limit idle restart failed"
WELCOME = FROM_SERVER["welcome"]
GIVEN = {k: v for k, v in WELCOME.items() if k != "type"}
ENDS = [each for each in FROM_SERVER.values() if each["type"] == "end"]
LATER, LATER_END = SHARED["unknown_from_server"]
read = FromServer.read


def test_a_code_of_a_close_ends_the_session_or_only_drops_the_link() -> None:
    drops = 1000, 1001, 1003, 1008, 1011, 1012, 1013, 4000, 4402, 4409
    each_near = *range(1000, 1016), *range(4400, 4431)
    closes: dict[int, str | None] = dict.fromkeys((*drops, *each_near))
    closes |= dict.fromkeys((1002, 1007, 1009, 4400), "refused")
    closes |= {4401: "expired", 4426: "outdated"}
    assert {code: CLOSED_AS.get(code) for code in closes} == closes
    assert closes | CLOSED_AS == closes
    assert all(Refused(each).reason == each for each in CLOSED_AS.values())
    assert all(Refused(each).reason == each for each in get_args(EndReason))
    assert not issubclass(Refused, OSError)


def test_a_message_that_breaks_the_protocol_closes_with_4400() -> None:
    broken = [each["text"] for each in SHARED["refused_from_server"][:2]]
    broken += ["", "null", '"welcome"', '{"on": true}', '{"type": 1}', '{"type": null}']
    numbers = "NaN", "Infinity", "-Infinity", "1" * 5000
    broken += ["[" * 8192, *(f'{{"type": "later", "x": [{n}]}}' for n in numbers)]
    broken += ["{}", "NaN", "\ufeff{}", '[{"type": "later"}]', '{"type": "later"} {}']
    broken += ['{"type": true}', '{"type": ["later"]}', "{'type': 'later'}"]
    broken += ['\ufeff{"type": "later"}', '{"type": "later", "x": "\n"}']
    for name in ("welcome", "the call ended", "the microphone is open in the call"):
        good = FROM_SERVER[name]
        for key in good.keys() - {"type"}:
            others: tuple[object, ...] = None, 1, ["a"], 0, 1.0, {}, [good[key]]
            broken += [json.dumps(good | {key: each}) for each in others]
            broken.append(json.dumps({k: v for k, v in good.items() if k != key}))
    broken += [f'{{"type": "mic", "on": "{each}"}}' for each in ("", "true", "false")]
    broken += [f'{{"type": "end", "reason": {each}}}' for each in ("true", "false")]
    for each in FROM_SERVER.values():
        broken += [json.dumps(each | {"later_field": float(n)}) for n in numbers[:3]]
    broken.append(json.dumps(WELCOME | {"resume": "B" * 65}))
    broken.append(json.dumps(WELCOME | {"resume": MIXED + SECRET}))
    assert {text: read(text) for text in broken} == dict.fromkeys(broken, 4400)
    nested: object = object()
    for _ in range(2000):
        nested = [nested]
    few_calls_left = json.dumps(nested, default=lambda _: read("[" * 8192))
    assert few_calls_left.strip("[]") == "4400"


def test_a_message_past_the_limit_of_bytes_closes_with_1009() -> None:
    for letter in ("a", "\u6b4c", "\u00e9"):
        text = f'{{"type": "later", "x": "{letter}"}}'
        short = len(text) - len(text.encode())
        assert read(text.ljust(8192 + short)) == json.loads(text)
        assert read(text.ljust(8191 + short)) == json.loads(text)
        for size in (8193, 9 * 1024):
            assert read(text.ljust(size + short)) == 1009
        for each in FROM_SERVER.values():
            whole = json.dumps(each | {"x": ""}, ensure_ascii=False)
            letters, left = divmod(8192 - len(whole.encode()), len(letter.encode()))
            full = each | {"x": letter * letters + "a" * left}
            assert read(json.dumps(full, ensure_ascii=False)) != 1009
            full["x"] += "a"
            assert read(json.dumps(full, ensure_ascii=False)) == 1009
    assert read("[" * 8193) == 1009
    ours = from_server.SECRET_CHARS, from_server.SERVER_MESSAGE_BYTES
    names = "secret_chars", "server_message_bytes"
    assert [*ours] == [LIMITS[name] for name in names]


def test_an_end_keeps_a_reason_of_the_relay_and_any_other_is_failed() -> None:
    only_here = ("host_ended", "outdated", "lost", "unreachable", "crashed", "off")
    dues = {each["reason"]: each["reason"] for each in ENDS}
    dues |= dict.fromkeys(("", "Limit", " limit", *only_here), "failed")
    dues[LATER_END["message"]["reason"]] = LATER_END["then"]
    dues |= {each: each for each in KEPT.split()}
    assert {*KEPT.split(), *only_here} == {*get_args(EndReason)}
    dues |= dict.fromkeys(("limit ", "LIMIT", "host", "limit idle", "end"), "failed")
    for reason, due in [*dues.items()]:
        end = {"type": "end", "reason": reason, "later_field": 1}
        assert read(json.dumps(end)) == end | {"reason": due}
        bare = {"reason": reason, "type": "end"}
        assert read(json.dumps(bare)) == bare | {"reason": due}


def test_a_welcome_is_read_and_the_rest_comes_as_it_is() -> None:
    crooked = [json.loads(each["text"]) for each in SHARED["refused_from_server"][2:]]
    known = [m for m in FROM_SERVER.values() if m["type"] in ("mic", "command")]
    known += [known[0] | {"later_field": None}, LATER["message"]]
    said = [*known, GIVEN | {"type": "later", "reason": "later", "on": None}, *crooked]
    said += [each | {"later_field": "NaN Infinity"} for each in known]
    said += [dict(reversed(each.items())) for each in known]
    types = "", "Welcome", "welcome ", "WELCOME", "Mic", "mic ", "End", "end.", " end"
    said += [{"type": each} for each in types]
    said += [WELCOME | {"type": each, "on": 1, "reason": 1} for each in types]
    said.append({"type": "command", "id": "mic", "name": "end", "args": WELCOME})
    assert [read(json.dumps(each)) for each in said] == said
    long = {"session": MIXED, "place": " S\u00e1bado " * 13, "resume": MIXED}
    second = GIVEN | {"resume": "C" * 43}
    empty = dict.fromkeys(GIVEN, "")
    sizes = [GIVEN | {"resume": (SECRET * 2)[:size]} for size in (0, 1, 63, 64)]
    mixed = {"session": MIXED * 2, "place": GIVEN["resume"], "resume": "\u00e9" * 64}
    names = {"session": "end", "place": "", "resume": "welcome"}
    welcomes = GIVEN, second, empty, GIVEN | {"resume": "B" * 64}, long
    for given in (*welcomes, *sizes, mixed, names):
        text = json.dumps({"type": "welcome", **given, "later_field": 1})
        assert read(text) == Welcome(**given)
        told = read(json.dumps({**dict(reversed(given.items())), "type": "welcome"}))
        assert isinstance(told, Welcome)
        assert (told.session, told.place, told.resume) == (*given.values(),)


def test_a_secret_goes_to_no_error_and_no_log(
    capfd: pytest.CaptureFixture[str],
    caplog: pytest.LogCaptureFixture,
    recorded: list[dict[str, Any]],
) -> None:
    caplog.set_level(logging.NOTSET)
    good = json.dumps(WELCOME | {"resume": SECRET})
    assert read(good) == Welcome(**GIVEN | {"resume": SECRET})
    changes = {"s1": '"', '"s1"': "NaN", "welcome": "mic", SECRET: SECRET * 2}
    unread = [good.replace(old, new) for old, new in changes.items()]
    unread += [good[:-1], good + "}", good.ljust(8193), "[" * 4000 + good, SECRET]
    assert {*map(type, map(read, unread))} == {int}
    for each in (LATER["message"], *FROM_SERVER.values()):
        read(json.dumps(each | {"id": SECRET, "reason": SECRET}))
    assert (*capfd.readouterr(), caplog.records, recorded) == ("", "", [], [])
