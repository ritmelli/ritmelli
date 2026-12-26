import json
from operator import methodcaller

from ritmelli.ports.session.from_server import Welcome
from ritmelli.ports.session.from_server_test import GIVEN, LATER, LATER_END
from ritmelli.ports.session.link_test import PING, WELCOME, raw, told
from ritmelli.ports.session.link_test import untold as untold
from ritmelli.ports.session.relay_test import FROM_SERVER, SHARED

UP = Welcome(**GIVEN)
ENDED = FROM_SERVER["the call ended"]
END = json.dumps(ENDED)


def framed(text: str) -> bytes:
    return b"\x81\x7e" + len(text.encode()).to_bytes(2) + text.encode()


def test_a_close_of_the_relay_ends_the_session_or_only_drops_the_link() -> None:
    closes = {1000: "drop", 1001: "drop", 4401: "expired", 4426: "outdated"}
    closes |= dict.fromkeys((1002, 1007, 1009, 4400), "refused")
    frames = [(b"\x88\x02" + n.to_bytes(2), due) for n, due in closes.items()]
    for frame, due in [*frames, (b"\x88\x00", "drop"), (PING, "drop")]:
        cut = methodcaller("abort") if frame == PING else raw(frame)
        assert told(0.0, cut)[:1] == [due]
        assert told(WELCOME, cut)[:2] == [UP, due]
        for last in (frame, PING * 2 + frame):
            assert told(last=last)[:1] == [due]
            assert told(WELCOME, last=last)[:2] == [UP, due]
    for status in (302, 503):
        assert told(status=status) == ["drop"]


def test_a_message_that_breaks_the_protocol_ends_the_session() -> None:
    for text in (each["text"] for each in SHARED["refused_from_server"][:2]):
        assert told(text, WELCOME) == ["refused", 4400]
        assert told(WELCOME, text, END) == [UP, "refused", 4400]
    wrong = {b'\x82\x0d{"type": "a"}': 4400, b"\x81\x01\xff": 1007, b"\xf1\x00": 1002}
    for frame, code in [*wrong.items()]:
        assert told(WELCOME, raw(frame)) == [UP, "refused", code]


def test_a_message_past_the_limit_of_bytes_ends_the_session() -> None:
    text, due = json.dumps(LATER["message"]), [UP, LATER["message"], ENDED, "end", 1000]
    for packs in (True, False):
        assert told(WELCOME, text.ljust(8192), END, packs=packs) == due
        for size in (8193, 9 * 1024):
            long = text.ljust(size)
            assert told(long, WELCOME, packs=packs) == ["refused", 1009]
            assert told(WELCOME, long, END, packs=packs) == [UP, "refused", 1009]
    past = raw(b"\x81\x7e" + (8193).to_bytes(2))
    assert told(WELCOME, past) == [UP, "refused", 1009]


def test_an_end_of_the_relay_is_final_before_and_after_its_welcome() -> None:
    for end, due in (ENDED, ENDED["reason"]), (LATER_END["message"], LATER_END["then"]):
        heard, text = [UP, end | {"reason": due}, "end"], json.dumps(end)
        assert told(text, WELCOME) == [due, 1000]
        assert told(WELCOME, text, END) == [*heard, 1000]
        for last in (framed(text), PING * 2 + framed(text)):
            assert told(last=last)[:1] == [due]
            assert told(WELCOME, last=last)[:3] == heard


def test_the_rest_comes_as_it_is_and_a_second_welcome_changes_nothing() -> None:
    said = [m for m in FROM_SERVER.values() if m["type"] in ("mic", "command")]
    said.append(LATER["message"])
    texts = [json.dumps(each) for each in said]
    second = json.dumps(FROM_SERVER["welcome"] | {"resume": "C" * 43})
    assert told(*texts, WELCOME, second, *texts, END) == [UP, *said, ENDED, "end", 1000]
