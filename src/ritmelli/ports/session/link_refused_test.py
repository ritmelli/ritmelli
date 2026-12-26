import json
from functools import partial
from operator import methodcaller

from ritmelli.ports.session.link import Refused, Welcome
from ritmelli.ports.session.link_test import WELCOME, Frame, New, Scripted, until, use
from ritmelli.ports.session.relay_test import FROM_SERVER, SHARED

GIVEN = {k: v for k, v in FROM_SERVER["welcome"].items() if k != "type"}
UP = Welcome(**GIVEN)
ENDS = [each for each in FROM_SERVER.values() if each["type"] == "end"]
END = json.dumps(ENDS[0])
raw = partial(methodcaller, "write")
abort = methodcaller("abort")


def told(*frames: Frame, status: int = 101, packs: bool = True) -> tuple[object, ...]:
    """What the link reads, how it ends, and the code the relay sees."""
    heard: list[object] = []
    how: list[str] = []

    async def used(new: New) -> None:
        one = new("1.2.0")
        try:
            heard.append(await one.open(invite="A", resume=None))
            heard.extend([each async for each in one.messages()])
            how.append("end")
        except (Refused, OSError) as over:
            how.append(over.reason if isinstance(over, Refused) else "drop")
        await one.close(1000)
        await until(lambda: how == ["drop"] or relay.codes)

    use(relay := Scripted(*frames, status=status, packs=packs), used)
    return heard, how[0], [*relay.codes, None][0]


def test_a_close_of_the_relay_ends_the_session_or_only_drops_the_link() -> None:
    closes = dict.fromkeys((1000, 1001, 1008, 1011, 1012, 1013, 4000, 4409), "drop")
    closes |= dict.fromkeys((1002, 1007, 1009, 4400), "refused")
    closes |= {4401: "expired", 4426: "outdated"}
    frames = [(raw(b"\x88\x02" + n.to_bytes(2)), due) for n, due in closes.items()]
    for frame, due in [*frames, (raw(b"\x88\x00"), "drop"), (abort, "drop")]:
        assert told(frame)[:2] == ([], due)
        assert told(WELCOME, frame)[:2] == ([UP], due)
    for status in (200, 302, 401, 404, 429, 503):
        assert told(status=status) == ([], "drop", None)


def test_a_message_that_breaks_the_protocol_ends_the_session() -> None:
    broken = [each["text"] for each in SHARED["refused_from_server"][:2]]
    broken += ["", "null", '"welcome"', '{"on": true}', '{"type": 1}', '{"type": null}']
    numbers = "NaN", "Infinity", "-Infinity", "1" * 5000
    broken += ["[" * 8192, *(f'{{"type": "later", "x": [{n}]}}' for n in numbers)]
    for name in ("welcome", "the call ended", "the microphone is open in the call"):
        good = FROM_SERVER[name]
        for key in good.keys() - {"type"}:
            broken += [json.dumps(good | {key: each}) for each in (None, 1, ["a"])]
            broken.append(json.dumps({k: v for k, v in good.items() if k != key}))
    broken.append(json.dumps(FROM_SERVER["welcome"] | {"resume": "B" * 65}))
    for text in broken:
        assert told(text, WELCOME) == ([], "refused", 4400)
        assert told(WELCOME, text, END) == ([UP], "refused", 4400)
    wrong = {b'\x82\x0d{"type": "a"}': 4400, b"\x81\x01\xff": 1007, b"\xf1\x00": 1002}
    for frame, code in [*wrong.items()]:
        assert told(WELCOME, raw(frame)) == ([UP], "refused", code)


def test_a_message_past_the_limit_of_bytes_ends_the_session() -> None:
    past = "refused", 1009
    for packs, letter in ((True, "a"), (True, "\u6b4c"), (False, "a")):
        text = f'{{"type": "later", "x": "{letter}"}}'
        short = len(text) - len(text.encode())
        due = [UP, json.loads(text), ENDS[0]], "end", 1000
        assert told(WELCOME, text.ljust(8192 + short), END, packs=packs) == due
        for size in (8193, 9 * 1024):
            long = text.ljust(size + short)
            assert told(long, WELCOME, packs=packs) == ([], *past)
            assert told(WELCOME, long, END, packs=packs) == ([UP], *past)
    assert told(WELCOME, raw(b"\x81\x7e" + (8193).to_bytes(2))) == ([UP], *past)


def test_an_end_of_the_relay_is_final_before_and_after_its_welcome() -> None:
    only_here = ("host_ended", "outdated", "lost", "unreachable", "crashed", "off")
    dues = {each["reason"]: each["reason"] for each in ENDS}
    dues |= dict.fromkeys(("later", "", "Limit", *only_here), "failed")
    for reason, due in [*dues.items()]:
        end = {"type": "end", "reason": reason, "later_field": 1}
        assert told(json.dumps(end), WELCOME) == ([], due, 1000)
        heard = [UP, end | {"reason": due}]
        assert told(WELCOME, json.dumps(end), END) == (heard, "end", 1000)


def test_the_rest_comes_as_it_is_and_a_second_welcome_changes_nothing() -> None:
    crooked = [json.loads(each["text"]) for each in SHARED["refused_from_server"][2:]]
    known = [m for m in FROM_SERVER.values() if m["type"] in ("mic", "command")]
    said = [*known, GIVEN | {"type": "later", "reason": "later", "on": 1}, *crooked]
    texts = [json.dumps(each) for each in said]
    second = json.dumps(FROM_SERVER["welcome"] | {"resume": "C" * 43})
    due = [UP, *said, ENDS[0]], "end", 1000
    assert told(*texts[:5], WELCOME, second, *texts, END) == due
    for given in (dict.fromkeys(GIVEN, ""), GIVEN | {"resume": "B" * 64}):
        welcome = json.dumps({"type": "welcome", **given})
        assert told(welcome, END) == ([Welcome(**given), ENDS[0]], "end", 1000)
