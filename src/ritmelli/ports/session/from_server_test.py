import json

from ritmelli.ports.session import from_server
from ritmelli.ports.session.from_server import CLOSED_AS, Refused, Welcome, read
from ritmelli.ports.session.relay_test import FROM_SERVER, LIMITS, SHARED

MIXED = " -_abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ01234567 "
WELCOME = FROM_SERVER["welcome"]
GIVEN = {k: v for k, v in WELCOME.items() if k != "type"}
ENDS = [each for each in FROM_SERVER.values() if each["type"] == "end"]
LATER, LATER_END = SHARED["unknown_from_server"]


def test_a_code_of_a_close_ends_the_session_or_only_drops_the_link() -> None:
    drops = 1000, 1001, 1003, 1008, 1011, 1012, 1013, 4000, 4402, 4409
    closes: dict[int, str | None] = dict.fromkeys(drops)
    closes |= dict.fromkeys((1002, 1007, 1009, 4400), "refused")
    closes |= {4401: "expired", 4426: "outdated"}
    assert {code: CLOSED_AS.get(code) for code in closes} == closes
    assert all(Refused(each).reason == each for each in CLOSED_AS.values())


def test_a_message_that_breaks_the_protocol_closes_with_4400() -> None:
    broken = [each["text"] for each in SHARED["refused_from_server"][:2]]
    broken += ["", "null", '"welcome"', '{"on": true}', '{"type": 1}', '{"type": null}']
    numbers = "NaN", "Infinity", "-Infinity", "1" * 5000
    broken += ["[" * 8192, *(f'{{"type": "later", "x": [{n}]}}' for n in numbers)]
    for name in ("welcome", "the call ended", "the microphone is open in the call"):
        good = FROM_SERVER[name]
        for key in good.keys() - {"type"}:
            broken += [json.dumps(good | {key: each}) for each in (None, 1, ["a"])]
            broken.append(json.dumps({k: v for k, v in good.items() if k != key}))
    broken.append(json.dumps(WELCOME | {"resume": "B" * 65}))
    assert {text: read(text) for text in broken} == dict.fromkeys(broken, 4400)


def test_a_message_past_the_limit_of_bytes_closes_with_1009() -> None:
    for letter in ("a", "\u6b4c"):
        text = f'{{"type": "later", "x": "{letter}"}}'
        short = len(text) - len(text.encode())
        assert read(text.ljust(8192 + short)) == json.loads(text)
        for size in (8193, 9 * 1024):
            assert read(text.ljust(size + short)) == 1009
    ours = from_server.SECRET_CHARS, from_server.SERVER_MESSAGE_BYTES
    names = "secret_chars", "server_message_bytes"
    assert [*ours] == [LIMITS[name] for name in names]


def test_an_end_keeps_a_reason_of_the_relay_and_any_other_is_failed() -> None:
    only_here = ("host_ended", "outdated", "lost", "unreachable", "crashed", "off")
    dues = {each["reason"]: each["reason"] for each in ENDS}
    dues |= dict.fromkeys(("", "Limit", " limit", *only_here), "failed")
    dues[LATER_END["message"]["reason"]] = LATER_END["then"]
    for reason, due in [*dues.items()]:
        end = {"type": "end", "reason": reason, "later_field": 1}
        assert read(json.dumps(end)) == end | {"reason": due}


def test_a_welcome_is_read_and_the_rest_comes_as_it_is() -> None:
    crooked = [json.loads(each["text"]) for each in SHARED["refused_from_server"][2:]]
    known = [m for m in FROM_SERVER.values() if m["type"] in ("mic", "command")]
    known += [known[0] | {"later_field": None}, LATER["message"]]
    said = [*known, GIVEN | {"type": "later", "reason": "later", "on": None}, *crooked]
    assert [read(json.dumps(each)) for each in said] == said
    long = {"session": MIXED, "place": " S\u00e1bado " * 13, "resume": MIXED}
    second = GIVEN | {"resume": "C" * 43}
    empty = dict.fromkeys(GIVEN, "")
    for given in (GIVEN, second, empty, GIVEN | {"resume": "B" * 64}, long):
        text = json.dumps({"type": "welcome", **given, "later_field": 1})
        assert read(text) == Welcome(**given)
