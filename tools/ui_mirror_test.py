import json
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.timeout(20)
SOURCE = Path(__file__).resolve().parent.parent / "ui" / "src"
PAGE = """
const { stringify } = JSON;
const timers = new Map();
let [now, last, shown] = [0, 0, () => {}];
globalThis.setTimeout = (fn, ms, ...given) => (timers.set(++last, [now + ms, () => fn(...given)]), last);
globalThis.clearTimeout = (id) => timers.delete(id);
globalThis.location = { reload() { throw Error("the page loaded again"); } };
globalThis.document = { hidden: false, addEventListener: (_, fn) => { shown = fn; } };

let [alive, closed, every, slow, delay, status] = [true, false, 1000 / 15, 0, 20, 200];
let [made, streams, asks, sent, heardAt, role] = [0, 0, 0, 0, 0, "phone"];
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
    heardAt = now;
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
async function pass(seconds, look = () => {}) {
  for (const end = now + seconds * 1000; now < end;) {
    now += 10;
    const due = [...timers].filter(([, [at]]) => at <= now);
    for (const [id, [, fn]] of due) if (timers.delete(id)) fn();
    if (due.length) await settled();
    look();
  }
}
const press = () => send("skip", {}).then((reply) => (reply.ok ? "done" : reply.error.key));
function show(on) { document.hidden = !on; shown(); }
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
const ways = [[cut, 12.5], [closes, 2.5], [mute, 11.5], [early, 11.5], [away, 12.5]];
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
    assert told == [[True, False, True, True, 1]] * 5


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


def test_out_of_view_a_page_asks_nothing_and_an_answer_it_waited_for_is_left() -> None:
    told = ran("""
[every, role] = [0, "pc"];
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
for (const each of ["phone", "public", "remote", "pc"]) {
  await back(each);
  mirror.subscribe(() => ask({ mirror, send }));
  await pass(1);
  delay = 5000;
  const long = press();
  delay = 20;
  show(false);
  await pass(5);
  const [kept, before] = [streams, sent];
  await pass(30);
  const asked = sent - before > 9;
  slow = 2000;
  show(true);
  await pass(1);
  const early = press();
  await pass(2);
  const late = press();
  await pass(1);
  say(each, kept, asked, await long, await early, await late);
}
""")
    assert told == [
        [-1, 1],
        [1, 0],
        *[
            [each, 0, False, "done", "send.no_reply", "done"]
            for each in ("phone", "public", "remote")
        ],
        ["pc", 1, True, "done", "done", "done"],
    ]


def test_in_any_order_of_drops_and_looks_away_the_page_tells_the_truth() -> None:
    told = ran("""
let seed = 7;
const pick = (many) => (seed = (seed * 48271) % 2147483647) % many;
const steps = {
  cut() { alive = false; }, back() { [alive, closed] = [true, false]; }, closes() { [alive, closed] = [true, true]; },
  hide() { show(false); }, show() { if (document.hidden) show(true); }, quiet() { every = 0; },
  sound() { every = 1000 / 15; }, batches() { every = 4000; }, rests() {},
};
const [wrong, done] = [new Set(), []];
let [since, was, had] = [0, "", 0];
function look() {
  const is = stringify([alive, closed, document.hidden]);
  if (is !== was) [since, was, had] = [now, is, cards];
  const wait = now - since;
  const bad = (what) => wrong.add(`${what} after ${done.slice(-6)}`);
  if (streams > (mirror.away ? 0 : 1)) bad("it keeps a connection too many");
  if (document.hidden) return;
  if ((!alive || closed) && wait > 13000 && online) bad("it never says it lost the pc");
  if (alive && !closed && wait > 16000 && (!online || now - heardAt > 4100)) bad("it never comes back");
  if (alive && !closed && wait > 11000 && cards > had) bad("it says it lost a pc that answers");
}
for (let n = 0; n < 900; n++) {
  const name = Object.keys(steps)[pick(9)];
  done.push(name);
  steps[name]();
  await settled();
  await pass([0.05, 1, 7, 20][pick(4)], look);
}
say([...wrong].slice(0, 5), done.length);
""")
    assert told == [[[], 900]]
