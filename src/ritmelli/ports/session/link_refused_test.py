import json
from operator import methodcaller

from ritmelli.ports.session.link import Welcome
from ritmelli.ports.session.link_test import MIXED, PING, WELCOME, raw, told
from ritmelli.ports.session.relay_test import FROM_SERVER, SHARED

GIVEN = {k: v for k, v in FROM_SERVER["welcome"].items() if k != "type"}
UP = Welcome(**GIVEN)
ENDS = [each for each in FROM_SERVER.values() if each["type"] == "end"]
END = json.dumps(ENDS[0])
LATER, LATER_END = SHARED["unknown_from_server"]


def framed(text: str) -> bytes:
    return b"\x81\x7e" + len(text.encode()).to_bytes(2) + text.encode()


def test_a_close_of_the_relay_ends_the_session_or_only_drops_the_link() -> None:
    drops = 1000, 1001, 1003, 1008, 1011, 1012, 1013, 4000, 4402, 4409
    closes = dict.fromkeys(drops, "drop")
    closes |= dict.fromkeys((1002, 1007, 1009, 4400), "refused")
    closes |= {4401: "expired", 4426: "outdated"}
    frames = [(b"\x88\x02" + n.to_bytes(2), due) for n, due in closes.items()]
    for frame, due in [*frames, (b"\x88\x00", "drop"), (PING, "drop")]:
        cut = methodcaller("abort") if frame == PING else raw(frame)
        assert told(0.0, cut)[:1] == [due]
        assert told(WELCOME, cut)[:2] == [UP, due]
        for last in (frame, PING * 2 + frame):
            assert told(last=last)[:1] == [due]
            assert told(WELCOME, last=last)[:2] == [UP, due]
    for status in (200, 302, 401, 404, 429, 503):
        assert told(status=status) == ["drop"]


def test_a_message_that_breaks_the_protocol_ends_the_session() -> None:
    broken = [each["text"] for each in SHARED["refused_from_server"][:2]]
    broken += ["", "null", '"welcome"', '{"on": true}', '{"type": 1}', '{"type": null}']
    numbers = "NaN", "Infinity", "-Infinity", "1" * 5000
    broken += [f'{{"type": "later", "x": [{n}]}}' for n in numbers]
    for name in ("welcome", "the call ended", "the microphone is open in the call"):
        good = FROM_SERVER[name]
        for key in good.keys() - {"type"}:
            broken += [json.dumps(good | {key: each}) for each in (None, 1, ["a"])]
            broken.append(json.dumps({k: v for k, v in good.items() if k != key}))
    broken.append(json.dumps(FROM_SERVER["welcome"] | {"resume": "B" * 65}))
    for text in broken:
        assert told(text, WELCOME) == ["refused", 4400]
        assert told(WELCOME, text, END) == [UP, "refused", 4400]
    wrong = {b'\x82\x0d{"type": "a"}': 4400, b"\x81\x01\xff": 1007, b"\xf1\x00": 1002}
    for frame, code in [*wrong.items()]:
        assert told(WELCOME, raw(frame)) == [UP, "refused", code]


def test_a_message_past_the_limit_of_bytes_ends_the_session() -> None:
    for packs, letter in ((True, "a"), (True, "\u6b4c"), (False, "a")):
        text = f'{{"type": "later", "x": "{letter}"}}'
        short = len(text) - len(text.encode())
        due = [UP, json.loads(text), ENDS[0], "end", 1000]
        assert told(WELCOME, text.ljust(8192 + short), END, packs=packs) == due
        for size in (8193, 9 * 1024):
            long = text.ljust(size + short)
            assert told(long, WELCOME, packs=packs) == ["refused", 1009]
            assert told(WELCOME, long, END, packs=packs) == [UP, "refused", 1009]
            assert told(WELCOME, last=framed(long))[:2] == [UP, "refused"]
    past = raw(b"\x81\x7e" + (8193).to_bytes(2))
    assert told(WELCOME, past) == [UP, "refused", 1009]


def test_an_end_of_the_relay_is_final_before_and_after_its_welcome() -> None:
    only_here = ("host_ended", "outdated", "lost", "unreachable", "crashed", "off")
    dues = {each["reason"]: each["reason"] for each in ENDS}
    dues |= dict.fromkeys(("", "Limit", " limit", *only_here), "failed")
    dues[LATER_END["message"]["reason"]] = LATER_END["then"]
    for reason, due in [*dues.items()]:
        end = {"type": "end", "reason": reason, "later_field": 1}
        heard, text = [UP, end | {"reason": due}, "end"], json.dumps(end)
        assert told(text, WELCOME) == [due, 1000]
        assert told(WELCOME, text, END) == [*heard, 1000]
        for last in (framed(text), PING * 2 + framed(text)):
            assert told(last=last)[:1] == [due]
            assert told(WELCOME, last=last)[:3] == heard


def test_the_rest_comes_as_it_is_and_a_second_welcome_changes_nothing() -> None:
    crooked = [json.loads(each["text"]) for each in SHARED["refused_from_server"][2:]]
    known = [m for m in FROM_SERVER.values() if m["type"] in ("mic", "command")]
    known += [known[0] | {"later_field": None}, LATER["message"]]
    said = [*known, GIVEN | {"type": "later", "reason": "later", "on": None}, *crooked]
    texts = [json.dumps(each) for each in said]
    second = json.dumps(FROM_SERVER["welcome"] | {"resume": "C" * 43, "later_field": 1})
    due = [UP, *said, ENDS[0], "end", 1000]
    assert told(*texts[:7], WELCOME, second, *texts, END) == due
    long = {"session": MIXED, "place": " S\u00e1bado " * 13, "resume": MIXED}
    for given in (dict.fromkeys(GIVEN, ""), GIVEN | {"resume": "B" * 64}, long):
        welcome = json.dumps({"type": "welcome", **given})
        assert told(welcome, END) == [Welcome(**given), ENDS[0], "end", 1000]
