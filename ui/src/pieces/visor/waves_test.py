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


def test_a_turn_while_offline_leaves_the_paused_record_for_reconnection() -> None:
    told = ran("""
role = "pc";
const { ask, waveOf } = await import(process.argv[1] + "/pieces/visor/waves.js");
const gate = Promise.withResolvers();
const other = navigator.locks.request("waveform", () => gate.promise);
const ref = "shelf:one";
const state = { playback: { track: { ref } } };
const screen = Object.create(mirror, { state: { value: state } });
mirror.subscribe(() => ask({ mirror: screen, send }));
await pass(1);
closed = true;
await pass(3);
gate.resolve();
await other;
await pass(1);
say(mirror.online, sent);
closed = false;
await pass(15);
say(mirror.online, sent, waveOf(ref)?.count);
""")
    assert told == [[False, 0], [True, 1, 1]]


def test_one_read_when_the_record_comes_back_still_starting() -> None:
    told = ran("""
const first = "shelf:one";
for (const when of ["starting", "started", "named"]) {
  const { ask, isKept } = await import(process.argv[1] + "/pieces/visor/waves.js?" + when);
  const gate = Promise.withResolvers();
  const other = navigator.locks.request("waveform", () => gate.promise);
  const screen = { online: true, current: true };
  const calls = [];
  async function draw(_, { ref }) {
    calls.push([ref, screen.state.playback.starting]);
    return { ok: true, data: { columns: "AQID" } };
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
  await play(first);
  say(when, calls, isKept(first));
}
""")
    assert told == [
        ["starting", [["shelf:one", False]], True],
        ["started", [["shelf:one", False]], True],
        ["named", [["shelf:one", True]], True],
    ]
