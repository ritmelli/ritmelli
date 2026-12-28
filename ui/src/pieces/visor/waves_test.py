import pytest

from tools.ui_mirror_test import ran

pytestmark = pytest.mark.timeout(20)


def test_back_on_the_same_stream_while_another_tab_has_the_turn() -> None:
    told = ran("""
const { ask, waveOf } = await import(process.argv[1] + "/pieces/visor/waves.js");
const gate = Promise.withResolvers();
const other = navigator.locks.request("waveform", () => gate.promise);
const stream = "youtube:one";
const requests = [];
let ready = Infinity;
async function waveform(_, { ref }) {
  requests.push(ref);
  if (now < ready) return { ok: false };
  return { ok: true, data: { columns: "AQID" } };
}
const screen = { current: true, online: true };
function play(ref) {
  screen.state = { playback: { track: { ref } } };
  ask({ mirror: screen, send: waveform });
}
play(stream);
await pass(0.65);
play("shelf:two");
await pass(0.65);
play(stream);
await pass(0.3);
say(requests.length);
ready = now + 7000;
gate.resolve();
await other;
await pass(9);
say(requests, waveOf(stream)?.count);
""")
    assert told == [[0], [["youtube:one"] * 5, 1]]


def test_three_tabs_take_turns_and_one_that_leaves_loses_its_place() -> None:
    told = ran("""
role = "pc";
await pass(1);
for (const leave of ["stay", "hide", "pagehide"]) {
  const gate = Promise.withResolvers();
  const calls = [];
  async function tab(id) {
    const { ask } = await import(process.argv[1] + "/pieces/visor/waves.js?" + leave + id);
    const draw = () => ask({ mirror, send() { calls.push(id); return gate.promise; } });
    draw();
    await settled();
    return draw;
  }
  await tab(1);
  const second = await tab(2);
  if (leave === "hide") show(false);
  if (leave === "pagehide") does("pagehide");
  await settled();
  if (leave === "hide") show(true);
  await tab(3);
  second();
  await settled();
  const before = [...calls];
  gate.resolve({ ok: false });
  await navigator.locks.request("waveform", () => {});
  say(leave, before, calls);
}
""")
    assert told == [
        ["stay", [1], [1, 2, 3]],
        ["hide", [1], [1, 3, 2]],
        ["pagehide", [1], [1, 3, 2]],
    ]


def test_the_first_state_after_an_outage_recovers_a_missed_turn() -> None:
    scenario = """
role = "pc";
const { ask, waveOf } = await import(process.argv[1] + "/pieces/visor/waves.js");
const gate = Promise.withResolvers();
const fresh = Promise.withResolvers();
const hold = () => navigator.locks.request("waveform", () => gate.promise);
const next = release === "queued" ? "shelf:next" : "";
let other = next ? null : hold();
let ref = "shelf:one";
const tell = EventSource.prototype.tell;
EventSource.prototype.tell = function(name, data) {
  if (name === "state") {
    data.rev = ref === "shelf:one" ? 1 : 2;
    data.state.playback = { track: { ref }, starting: false };
  }
  tell.call(this, name, data);
};
async function read(cmd, args) {
  say(args.ref, !!before && mirror.state !== before);
  const got = await send(cmd, args);
  if (release === "timeout") return { ok: false, error: { key: "kernel.timeout" } };
  if (next && args.ref === ref) other = hold();
  if (!got.ok && release === "late") await fresh.promise;
  return got;
}
let before;
mirror.subscribe(() => {
  if (before && release === (mirror.online ? "open" : "offline")) gate.resolve();
  if (before && mirror.state !== before) fresh.resolve();
  ask({ mirror, send: read }, next);
});
if (release === "timeout") gate.resolve();
await pass(1);
before = mirror.state;
closed = true;
if (release === "drop" || release === "late" || next) setTimeout(gate.resolve, 300);
await pass(outage);
say(mirror.online, sent);
ref = back;
slow = 200;
closed = false;
await pass(5);
await other;
say(mirror.online, sent, waveOf(ref)?.count);
if (next) say(waveOf(next)?.count);
"""
    for back in ("shelf:one", "shelf:two"):
        for outage, release in ((4, "offline"), (4, "open"), (0.5, "open")):
            setup = f'const back = "{back}", outage = {outage}, release = "{release}";'
            assert ran(setup + scenario) == [
                [outage == 0.5, 0],
                [back, True],
                [True, 1, 1],
            ]
        for release in ("drop", "late"):
            setup = f'const back = "{back}", outage = 0.6, release = "{release}";'
            assert ran(setup + scenario) == [
                ["shelf:one", False],
                [True, 1],
                [back, True],
                [True, 2, 1],
            ]
    setup = 'const back = "shelf:one", outage = 0.6;'
    assert ran(setup + 'const release = "timeout";' + scenario) == [
        ["shelf:one", False],
        [True, 1],
        [True, 1, None],
    ]
    assert ran(setup + 'const release = "queued";' + scenario) == [
        ["shelf:one", False],
        ["shelf:next", False],
        [True, 2],
        ["shelf:next", True],
        [True, 3, 1],
        [1],
    ]


def test_a_returning_record_needs_one_read_and_a_queued_stream_keeps_growing() -> None:
    told = ran("""
const first = "shelf:one";
const stream = "youtube:two";
for (const when of ["starting", "started", "named"]) {
  const { ask, isKept, waveOf } = await import(process.argv[1] + "/pieces/visor/waves.js?" + when);
  const gate = Promise.withResolvers();
  const other = navigator.locks.request("waveform", () => gate.promise);
  const screen = { online: true, current: true };
  const calls = [];
  let reads = 0;
  async function draw(_, { ref }) {
    if (ref !== stream) calls.push([ref, screen.state.playback.starting]);
    const columns = ref === stream ? "AQID".repeat(++reads) : "AQID";
    return { ok: true, data: { columns } };
  }
  async function play(ref, starting = false, ...named) {
    screen.state = { playback: { track: { ref }, starting } };
    ask({ mirror: screen, send: draw }, ...named);
    await settled();
  }
  await play(first);
  await play("shelf:two");
  await play(first, true, when === "named" ? first : "");
  if (when === "started") await play(first);
  gate.resolve();
  await other;
  await pass(0.4);
  await play(first, false, stream);
  await pass(1);
  const queued = waveOf(stream)?.count;
  await play(stream, false, first);
  await pass(5);
  say(when, calls, isKept(first), queued, waveOf(stream)?.count);
}
""")
    assert told == [
        ["starting", [["shelf:one", False]], True, 1, 4],
        ["started", [["shelf:one", False]], True, 1, 4],
        ["named", [["shelf:one", True]], True, 1, 4],
    ]


def test_both_tabs_get_the_next_record_when_the_first_read_outlasts_its_reply() -> None:
    told = ran("""
role = "pc";
await pass(1);
const tabs = await Promise.all([1, 2].map(id => import(process.argv[1] + "/pieces/visor/waves.js?" + id)));
const long = "shelf:long", short = "shelf:short";
const screen = { current: true, online: true };
const calls = [];
const timeout = 10000;
let free = now;
function read(_, { ref }) {
  calls.push(ref);
  free = Math.max(free, now) + (ref === long ? 16000 : 0);
  const wait = free - now;
  const reply = wait > timeout
    ? { ok: false, error: { key: "kernel.timeout" } }
    : { ok: true, data: { columns: "AQID" } };
  return new Promise(resolve => setTimeout(resolve, Math.min(wait, timeout), reply));
}
async function play(ref) {
  screen.state = { playback: { track: { ref } } };
  for (const tab of tabs) tab.ask({ mirror: screen, send: read });
  await settled();
}
await play(long);
await pass(11);
await play(short);
await pass(22);
await play(short);
say(tabs.map(tab => tab.waveOf(short)?.count));
await play(long);
say(calls);
""")
    assert told == [
        [[1, 1]],
        [["shelf:long", "shelf:short", "shelf:short", "shelf:long"]],
    ]
