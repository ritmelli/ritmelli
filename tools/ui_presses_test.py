import pytest
from ui_mirror_test import PAGE, ran

pytestmark = pytest.mark.timeout(20)
PRESSES = """
const { alone, ofPress } = await import(process.argv[1] + "/presses.js");
const [slider, other, field] = [{ type: "range" }, { type: "range" }, { type: "search" }];
const one = { pointerId: 2, buttons: 1, detail: 1, target: slider };
const [two, hover] = [{ ...one, pointerId: 3, target: other }, { pointerId: 1, buttons: 0 }];
const [beside, mouse] = [{ ...one, pointerId: 4 }, { ...one, pointerId: 1, isPrimary: true }];
const [noPointer, safari] = [{ pointerId: -1, detail: 0 }, { detail: 1 }];
const [space, enter, again] = [{ code: "Space" }, { code: "Enter" }, { code: "Enter", repeat: true }];
const [shift, dialog] = [{ code: "ShiftLeft" }, {}];
const confirm = (at) => { at(); does("submit", { target: { closest: () => dialog } }); };
const closes = () => does("close", { target: dialog });
const down = (at) => does("pointerdown", at);
const move = (at) => does("pointermove", at);
const up = (at) => does("pointerup", at);
const click = (at) => does("click", at);
const tap = (at) => { down(at); up(at); click(at); };
async function wrong(rows, right) {
  const others = [];
  for (const [name, [first, old, now]] of Object.entries(rows)) {
    slow = 0;
    show(false);
    show(true);
    await pass(1);
    first();
    slow = 500;
    show(false);
    show(true);
    await pass(0.1);
    old();
    await pass(1);
    const sending = now() ?? sends();
    await pass(1);
    if (await sending !== right) others.push(name);
  }
  say(Object.keys(rows).length, others);
}
const no = () => {};
let timer;
"""


def test_a_press_that_began_on_the_state_of_before_sends_nothing() -> None:
    told = ran(
        PRESSES
        + """
await wrong({
  "a tap": [no, () => down(one), () => { up(one); click(one); }],
  "a tap from before the page left": [() => down(one), no, () => { up(one); click(one); }],
  "the click of the first of two taps": [no, () => { down(one); up(one); }, () => { down(two); click(one); }],
  "a tap in Safari": [no, () => { down(one); up(one); }, () => click(safari)],
  "a label": [no, () => down(one), () => { up(one); click(one); click(noPointer); }],
  "a drag as another finger moves": [no, () => down(one), () => { down(two); move(one); move(two); does("input", one); }],
  "a drag as the mouse holds the same slider": [no, () => down(one), () => { down(mouse); move(one); does("input", one); }],
  "the end of that drag": [no, () => down(one), () => { down(two); up(one); up(two); does("change", one); }],
  "a drag that the page takes back": [no, () => down(one), () => { down(two); does("pointercancel", one); }],
  "a confirmation, with another key before it closes": [no, () => down(one), () => {
    confirm(() => { up(one); click(one); });
    does("keydown", shift);
    closes();
  }],
  "a drag after another key": [no, () => down(one), () => { does("keydown", shift); move(one); does("input", one); }],
  "an Enter whose click comes later": [no, () => does("keydown", enter), () => { does("keypress", enter); click(noPointer); }],
  "a held key on a slider under a finger": [no, () => does("keydown", enter), () => { down(one); does("keydown", again); does("input", one); }],
  "a held Enter": [no, () => does("keydown", enter), () => { tap(two); does("keydown", again); click(noPointer); }],
  "a Space let go": [no, () => does("keydown", space), () => { tap(two); does("keyup", space); click(noPointer); }],
  "a key held since another page": [no, no, () => { tap(two); does("keydown", { ...again, code: "KeyA" }); }],
  "a timer": [no, () => { down(one); timer = ofPress(sends); }, () => { tap(two); return timer(); }],
  "what the page does for it": [no, () => tap(one), () => does("input", { isTrusted: false })],
}, "send.no_reply");
"""
    )
    assert told == [[18, []]]


def test_a_press_that_begins_on_the_state_of_now_is_sent_whatever_came_before() -> None:
    told = ran(
        PRESSES
        + """
const old = () => { down(one); up(one); setTimeout(click, 10, one); };
await wrong({
  "a tap": [no, old, () => tap(two)],
  "a tap in Safari": [no, old, () => { down(two); up(two); click(safari); }],
  "a key in Safari after a drag": [no, () => { down(one); up(one); }, () => { does("keydown", enter); click({ detail: 0 }); }],
  "a key as the mouse passes": [no, old, () => { does("keydown", enter); move(hover); }],
  "a drag as an old finger moves": [no, () => down(one), () => { down(two); move(two); move(one); does("input", two); }],
  "a press on a slider that an old finger moves": [no, () => down(one), () => { move(one); down(beside); does("input", beside); }],
  "a confirmation, as an old key is let go before it closes": [no, () => does("keydown", shift), () => {
    confirm(() => tap(two));
    does("keyup", shift);
    closes();
  }],
  "a dialog that closes with no form": [no, old, () => { tap(two); does("close", { target: {} }); }],
  "a key on a slider under an old finger": [no, () => down(one), () => { does("keydown", enter); does("input", one); }],
  "a list of the system beside an old finger": [no, () => down(one), () => does("change", two)],
  "a slider moved with neither, under a finger that lifted unheard": [() => down(one), no, () => does("change", one)],
  "a slider moved with neither, under an old finger and beside a new one": [no, () => down(one), () => { down(two); does("change", one); }],
  "a text with no key, as an old finger moves on its field": [no, () => down({ ...one, target: field }), () => {
    move({ ...one, target: field });
    down(two);
    does("beforeinput", { target: field });
    does("input", { target: field });
  }],
  "a slider whose old finger the page took back": [no, () => { down(one); does("pointercancel", one); }, () => does("change", one)],
  "a slider that an old finger left unheard": [() => down(one), no, () => {
    const next = { ...two, target: slider, isPrimary: true };
    down(next);
    does("input", next);
  }],
  "a key as an old timer ends": [no, () => { tap(one); timer = ofPress(sends); }, () => { does("keydown", enter); timer(); }],
  "a click with no pointer and no key": [no, old, () => click(noPointer)],
  "a click of a screen reader that counts one": [no, old, () => click({ pointerId: -1, detail: 1 })],
  "the same in Safari": [no, old, () => click(safari)],
  "a slider moved with neither": [no, old, () => does("input")],
  "a list of the system": [no, old, () => does("change")],
  "a dictated text": [no, old, () => does("beforeinput")],
  "a click after the page lost a release": [() => does("keydown", space), no, () => click(noPointer)],
  "what the page asks by itself": [no, old, () => alone(sends)],
}, "done");
for (role of ["pc", "public"]) {
  await wrong({ [role]: [() => down(one), no, () => { up(one); click(one); }] }, "done");
}
"""
    )
    assert told == [[24, []], [1, []], [1, []]]


def test_what_began_before_a_session_ended_sends_nothing_and_waits_for_nothing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    unmarked, marked = "() => null", '() => ({ content: "http://link/" })'
    monkeypatch.setattr("ui_mirror_test.PAGE", PAGE.replace(unmarked, marked))
    told = ran(
        PRESSES
        + """
const went = [];
let [wire, replies] = [];
globalThis.WebSocket = class {
  static OPEN = 1;
  readyState = 1;
  constructor() { wire = this; }
  addEventListener(name, fn) { if (name === "message") this.tell = (given) => fn({ data: stringify(given) }); }
  close() {}
  send(text) {
    const { id, name } = JSON.parse(text);
    const reply = () => this.tell({ type: "reply", id, ok: true });
    if (went.push(name) === 1) replies = reply;
    else reply();
  }
};
const ends = (on = wire) => on.tell({ type: "status", is: "no_session" });
const begins = () => {
  wire.tell({ type: "status", is: "on" });
  wire.tell({ type: "state", rev: 5, state: {} });
  down(two);
};
const back = async () => { show(false); show(true); await pass(1); };
const ways = {
  async "another session"() { ends(); begins(); },
  async "one hidden in between"() { ends(); await back(); begins(); },
  async "one that ended out of view"() { show(false); ends(); await back(); begins(); },
  async "one that ended on the way back"() { show(false); show(true); ends(); await pass(1); begins(); },
  async "one whose end comes late"(before) { await back(); begins(); ends(before); },
  async "a return into view"() { await back(); begins(); },
  async "a refused pass"() { status = 401; await back(); down(two); },
};
await pass(1);
begins();
does("keydown", again);
const early = sends();
replies();
say("a key held since another page", await early, went.splice(0));
for (const [name, happens] of Object.entries(ways)) {
  const first = [];
  down(one);
  sends().then((key) => first.push(key));
  await happens(wire);
  await settled();
  first.push("the reply comes");
  replies();
  await settled();
  up(one);
  const held = await sends();
  does("keydown", { ...again, code: "KeyA" });
  const unseen = await sends();
  up(two);
  say(name, first, held, unseen, await sends(), went.splice(0), mirror.outage);
}
"""
    )
    over, before, comes = "session_over", "send.no_reply", "the reply comes"
    ended, new = [[over, comes], over], ["done", ["skip", "skip"], None]
    assert told == [
        ["a key held since another page", "done", ["skip"]],
        ["another session", *ended, over, *new],
        ["one hidden in between", *ended, over, *new],
        ["one that ended out of view", *ended, before, *new],
        ["one that ended on the way back", *ended, before, *new],
        ["one whose end comes late", *ended, over, *new],
        ["a return into view", [comes, "done"], *[before] * 2, *new],
        ["a refused pass", *ended, over, before, ["skip"], "not_known"],
    ]
