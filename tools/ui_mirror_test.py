import json
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.timeout(20)
SOURCE = Path(__file__).resolve().parent.parent / "ui" / "src"
PAGE = """
const { stringify } = JSON;
const timers = new Map();
let [now, last] = [0, 0];
globalThis.setTimeout = (fn, ms = 0, ...given) => (timers.set(++last, [now + ms, () => fn(...given)]), last);
globalThis.clearTimeout = (id) => timers.delete(id);
globalThis.location = { reload() { throw Error("the page loaded again"); } };
const heard = {};
const does = (name, given) => { for (const fn of heard[name] ?? []) fn({ isTrusted: true, ...given }); };
globalThis.addEventListener = (name, fn) => { (heard[name] ??= []).push(fn); };
globalThis.document = { hidden: false, addEventListener, querySelector: () => null };

let [alive, closed, every, slow, delay, status] = [true, false, 1000 / 15, 0, 20, 200];
let [role, made, streams, asks, sent] = ["phone", 0, 0, 0, 0];
globalThis.EventSource = class {
  heard = {};
  up = true;
  constructor() {
    made++;
    streams++;
    for (const second of [0, 1, 3, 7, 15]) setTimeout(() => this.reach(), second * 1000 + 10);
  }
  addEventListener(name, fn) { this.heard[name] = fn; }
  close() { streams -= this.up; this.up = false; }
  tell(name, given) { if (this.up && alive) this.heard[name]({ data: stringify(given) }); }
  reach() {
    if (!alive || this.opened || !this.up) return;
    if (closed) return this.heard.error();
    this.opened = true;
    this.heard.open();
    this.tell("caps", { role, commands: [], run: "one" });
    setTimeout(() => { this.tell("state", { rev: made, state: { playback: { track: { ref: "youtube:one" } } } }); this.beat(); }, slow);
  }
  beat() {
    if (!this.up) return;
    if (!alive) return setTimeout(() => this.beat(), 500);
    if (closed) return this.heard.error();
    if (every) this.tell("meter", { frame: now });
    setTimeout(() => this.beat(), every || 1000);
  }
};
globalThis.fetch = (path, { method, signal }) => new Promise((done, fail) => {
  if (method === "HEAD") asks++;
  else sent++;
  signal?.addEventListener("abort", () => fail(signal.reason));
  setTimeout(function answer() {
    if (!alive) return method === "HEAD" || setTimeout(answer, 500);
    if (closed) return fail(Error());
    done(new Response(method === "HEAD" ? null : stringify({ ok: true, data: { columns: "AQID" } }), { status }));
  }, delay);
});

const { mirror } = await import(process.argv[1] + "/mirror.js");
const { send } = await import(process.argv[1] + "/send.js");
let [online, cards] = [true, 0];
mirror.subscribe(() => { cards += online && !mirror.online; online = mirror.online; });
const settled = () => new Promise((done) => setImmediate(done));
async function pass(seconds) {
  for (const end = now + seconds * 1000; now < end;) {
    now += 10;
    const due = [...timers].filter(([, [at]]) => at <= now);
    for (const [id, [, fn]] of due) if (timers.delete(id)) fn();
    if (due.length) await settled();
  }
}
const sends = () => send("skip", {}).then((reply) => (reply.ok ? "done" : reply.error.key));
function press() { does("keydown", { code: "Enter" }); return sends(); }
function show(on) { document.hidden = !on; does("visibilitychange"); }
const say = (...given) => console.log(stringify(given));
"""


def ran(script: str, /) -> list[object]:
    node = ["node", "--input-type=module", "-e", PAGE + script, SOURCE.as_uri()]
    done = subprocess.run(node, capture_output=True, encoding="utf-8")
    assert done.returncode == 0, done.stderr
    return [json.loads(line) for line in done.stdout.splitlines()]


def test_a_page_in_view_says_in_time_that_it_lost_the_pc_and_comes_back() -> None:
    told = ran("""
const cut = () => { alive = false; };
const closes = () => { closed = true; };
const mute = async () => { every = 0; show(false); show(true); await pass(1); cut(); };
const early = async () => { slow = 5000; show(false); show(true); await pass(1); cut(); };
const away = async () => { show(false); cut(); await pass(60); show(true); };
const again = async () => { cut(); await pass(11); show(false); show(true); };
const ways = [[cut, 12.5], [closes, 2.5], [mute, 11.5], [early, 11.5], [away, 12.5], [again, 2.5]];
for (const [happens, wait] of ways) {
  await happens();
  await pass(wait - 0.2);
  const before = online;
  await pass(0.4);
  const after = online;
  [alive, closed, every, slow] = [true, false, 1000 / 15, 0];
  await pass(20);
  say(before, after, online, now - mirror.meter.frame < 100, streams);
}
""")
    assert told == [[True, False, True, True, 1]] * 6


def test_a_network_that_answers_shows_no_card_and_only_the_app_counts() -> None:
    told = ran("""
const tries = {
  async batches() { every = 4000; await pass(60); },
  async quiet() { every = 0; await pass(61); },
  async "slow answers"() { [every, delay] = [0, 3900]; await pass(60); },
  async "a long state"() { [slow, delay] = [40000, 1000]; show(false); show(true); await pass(60); },
  async "a cut of 5 s"() { alive = false; await pass(5); alive = true; await pass(10); },
  async "a cut of 11 s"() { alive = false; await pass(11); alive = true; await pass(10); },
  async "another app"() { [every, status] = [0, 404]; await pass(23); },
};
for (const [name, happens] of Object.entries(tries)) {
  [every, slow, delay] = [1000 / 15, 0, 20];
  show(false);
  show(true);
  await pass(1);
  [asks, made, cards] = [0, 0, 0];
  await happens();
  say(name, cards, made - (name === "a long state"), asks);
}
""")
    assert told == [
        ["batches", 0, 0, 0],
        ["quiet", 0, 0, 10],
        ["slow answers", 0, 0, 6],
        ["a long state", 0, 0, 5],
        ["a cut of 5 s", 0, 0, 0],
        ["a cut of 11 s", 0, 1, 1],
        ["another app", 0, 3, 3],
    ]


def test_a_press_with_the_card_up_is_not_sent_and_one_from_before_still_waits() -> None:
    told = ran("""
await pass(1);
alive = false;
await pass(1);
let first = "waits";
press().then((key) => { first = key; });
await pass(14);
say(online, first, await press(), sent);
alive = true;
await pass(12);
say(online, first, sent);
const quick = press();
await pass(0.1);
say(await quick, sent);
""")
    assert told == [
        [False, "waits", "send.no_reply", 1],
        [True, "done", 1],
        ["done", 2],
    ]


def test_a_code_typed_on_the_pairing_screen_with_the_app_out_of_reach_is_sent() -> None:
    told = ran("""
role = "public";
const code = { code: "123456", device: "" };
const pair = () => send("pair", code).then(({ ok }) => ok);
await pass(1);
alive = false;
await pass(14);
const early = pair();
await pass(1);
alive = true;
const late = pair();
await pass(1);
say(online, await early, await late, sent);
""")
    assert told == [[False, True, True, 2]]


def test_out_of_view_a_page_asks_nothing_and_an_answer_it_waited_for_is_left() -> None:
    told = ran("""
every = 0;
await pass(1);
for (const wait of [3, 7]) {
  alive = false;
  await pass(wait);
  show(false);
  [asks, made] = [0, 0];
  await pass(60);
  say(asks, made, online);
  alive = true;
  show(true);
  await pass(1);
}
""")
    assert told == [[0, 0, True]] * 2


def test_out_of_view_only_the_page_of_the_pc_keeps_its_connection_and_its_ways() -> (
    None
):
    told = ran("""
const { ask } = await import(process.argv[1] + "/pieces/visor/waves.js");
const back = async (each) => { [role, slow] = [each, 0]; show(false); show(true); await pass(1); };
slow = 3000;
await pass(1);
show(false);
await pass(1);
say(mirror.rev, streams);
await pass(9);
say(mirror.rev, streams);
for (const each of ["phone", "public", "pc"]) {
  await back(each);
  mirror.subscribe(() => ask({ mirror, send }));
  await pass(1);
  show(false);
  await pass(5);
  const [kept, before] = [streams, sent];
  await pass(30);
  const asked = sent - before > 9;
  slow = 15000;
  show(true);
  await pass(1);
  const early = press();
  await pass(15);
  const late = press();
  const pressed = sent;
  await pass(3);
  say(each, kept, asked, await early, await late, sent > pressed);
}
""")
    assert told == [
        [-1, 1],
        [1, 0],
        ["phone", 0, False, "send.no_reply", "done", True],
        ["public", 0, False, "done", "done", True],
        ["pc", 1, True, "done", "done", True],
    ]
