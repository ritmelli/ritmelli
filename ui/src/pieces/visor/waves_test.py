import pytest

from tools.ui_mirror_test import ran

pytestmark = pytest.mark.timeout(20)

PAGE = """
role = "pc";
const tab = id => import(process.argv[1] + "/pieces/visor/waves.js?" + id);
const request = navigator.locks.request.bind(navigator.locks), locks = navigator.locks.query.bind(navigator.locks);
const gate = Promise.withResolvers(), hold = () => request("waveform", () => gate.promise);
const calls = [], first = "shelf:one", second = "shelf:two", stream = "youtube:one";
const bars = (n = 1) => ({ ok: true, data: { columns: "AQID".repeat(n) } });
const timeout = { ok: false, error: { key: "kernel.timeout" } };
function delayQuery(until, skip = 0) { navigator.locks.query = async () => { const q = await locks(); if (skip-- <= 0) await until; return q; }; }
const delayLock = (until, busy = false) => (n, o, f) => request(n, o, lock => lock && !busy ? f(lock) : until.then(() => f(lock)));
"""
DECK = """
const screen = { current: true, online: true }, tabs = [await tab(1)];
async function play(ref, starting = false, ...named) {
  screen.state = { playback: { track: { ref }, starting } };
  for (const page of tabs) page.ask({ mirror: screen, send: read }, ...named);
  await settled();
}
"""
PAUSED = """
let ref = first;
const { ask, waveOf } = await tab(1), tell = EventSource.prototype.tell;
EventSource.prototype.tell = function(name, data) {
  const playback = { track: { ref }, starting: false, status: "paused" };
  tell.call(this, name, name === "state" ? { rev: ref === first ? 1 : 2, state: { playback } } : data);
};
"""


def test_back_on_the_same_stream_while_another_tab_has_the_turn() -> None:
    script = """
const other = hold();
function read(_, { ref }) { calls.push(ref); return now < ready ? { ok: false } : bars(); }
for (const ref of document.hidden ? [] : [stream, second]) { await play(ref); await pass(0.65); }
await play(stream); await pass(0.3); say(calls.length);
const ready = now + (document.hidden ? 0 : 7000); gate.resolve(); await other; await pass(document.hidden ? 2.5 : 9);
say(calls, tabs[0].waveOf(stream)?.count);
"""
    assert ran(PAGE + DECK + script) == [[0], [["youtube:one"] * 5, 1]]
    assert ran(PAGE + DECK + "show(false);" + script) == [[0], [["youtube:one"], 1]]


def test_three_tabs_take_turns_and_one_that_leaves_loses_its_place() -> None:
    script = """
const draw = async id => { (await tab(id)).ask({ mirror, send() { calls.push(id); return gate.promise; } }); await settled(); };
await pass(1); await draw(1); await draw(2);
if (leave === "hide") { show(false); await settled(); show(true); }
if (leave === "pagehide") { does("pagehide"); await settled(); }
await draw(3); await draw(2); say(calls);
gate.resolve(bars()); await request("waveform", () => say(calls));
"""
    for leave in ("stay", "hide", "pagehide"):
        order = [1, 2, 3] if leave == "stay" else [1, 3, 2]
        assert ran(PAGE + f'const leave = "{leave}";' + script) == [[[1]], [order]]


def test_a_paused_record_on_return_before_or_after_the_lock_answer() -> None:
    script = """
crypto.randomUUID = undefined;
const late = Promise.withResolvers(), refused = order === "refused", other = refused && hold();
navigator.locks.request = delayLock(late.promise);
let stale = order === "delete" ? ["waveform " + first + " old"] : [], checks = 0;
globalThis.caches = {
  async keys() { if (order === "keys" && ++checks === 2) await late.promise; return stale; },
  delete() { stale = []; return late.promise; }, open() { if (!sent) say("marked before send"); return late.promise; }
};
if (!(order in caches)) delayQuery(late.promise);
if (refused || order === "again") show(false);
mirror.subscribe(() => ask({ mirror, send })); await pass(1);
if (order === "again") { show(true); await pass(0.2); }
if (!refused) {
  show(false); await settled();
  await request("waveform", { ifAvailable: true }, lock => say(!!lock));
  if (order !== "after" && !(order in caches)) late.resolve();
  await pass(0.1); say((await locks()).held.length, sent);
}
show(true); await pass(0.2); late.resolve(); await pass(0.2);
gate.resolve(); await other; await pass(2); say(mirror.rev, sent, waveOf(first)?.count);
"""
    for order in ("before", "after", "refused", "again", "keys", "delete"):
        held = [] if order == "refused" else [[True], [0, 0]]
        actual = ran(PAGE + PAUSED + f'const order = "{order}";' + script)
        assert actual == [*held, [1, 1, 1]]


def test_the_first_state_after_an_outage_recovers_a_missed_turn() -> None:
    script = """
const fresh = Promise.withResolvers(), next = release === "queued" ? "shelf:next" : "";
let before, other = next || release === "timeout" ? null : hold();
async function read(cmd, args) {
  say(args.ref, !!before && mirror.state !== before);
  const got = await send(cmd, args);
  if (next && args.ref === ref) other = hold();
  if (!got.ok && release === "late") await fresh.promise;
  return release === "timeout" ? timeout : got;
}
mirror.subscribe(() => {
  if (before && release === (mirror.online ? "open" : "offline")) gate.resolve();
  if (before && mirror.state !== before) fresh.resolve();
  ask({ mirror, send: read }, next);
});
await pass(1); before = mirror.state; closed = true;
if (release === "drop" || release === "late" || next) setTimeout(gate.resolve, 300);
await pass(outage); say(mirror.online, sent); ref = back; slow = 200; closed = false;
await pass(5); await other; say(mirror.online, sent, waveOf(ref)?.count); if (next) say(waveOf(next)?.count);
"""

    def during(at: str, back: str = "shelf:one", gap: float = 0.6) -> list[object]:
        setup = f'const back = "{back}", outage = {gap}, release = "{at}";'
        return ran(PAGE + PAUSED + setup + script)

    one, next_up = ["shelf:one", False], ["shelf:next", False]
    for back in ("shelf:one", "shelf:two"):
        for outage, release in ((4, "offline"), (4, "open"), (0.5, "open")):
            expected = [[outage == 0.5, 0], [back, True], [True, 1, 1]]
            assert during(release, back, outage) == expected
        for release in ("drop", "late"):
            assert during(release, back) == [one, [True, 1], [back, True], [True, 2, 1]]
    assert during("timeout") == [one, [True, 1], [True, 1, None]]
    queued = [one, next_up, [True, 2], ["shelf:next", True], [True, 3, 1], [1]]
    assert during("queued") == queued


def test_a_returning_record_needs_one_read_and_a_queued_stream_keeps_growing() -> None:
    script = """
const other = hold(), { waveOf, isKept } = tabs[0], late = Promise.withResolvers();
let reads = 0, lookups = 0;
function read(_, { ref }) {
  if (ref === stream) return bars(++reads);
  say(ref, screen.state.playback.starting); return bars();
}
await play(first); await play(second); await play(first, true, when === "named" ? first : "");
if (when === "started") await play(first);
gate.resolve(); await other; await settled();
await play(first, false, stream); await pass(1); const queued = waveOf(stream)?.count;
await play(stream, false, first); await pass(5); say(isKept(first), queued, waveOf(stream)?.count);
delayQuery(late.promise, 1); globalThis.caches = { keys() { return ++lookups === 1 ? [] : new Promise(() => {}); } };
await play(second); await play(stream); late.resolve(); await settled(); await pass(3);
say(lookups, (await locks()).held.length, waveOf(stream)?.count);
"""
    for when in ("starting", "started", "named"):
        actual = ran(PAGE + DECK + f'const when = "{when}";' + script)
        assert actual == [["shelf:one", when == "named"], [True, 1, 4], [1, 0, 6]]


def test_both_tabs_get_the_next_record_when_the_first_read_outlasts_its_reply() -> None:
    worker = """
await pass(1); performance.now = () => now;
if (how !== "together") globalThis.caches = Object.assign(new Set(), { open: Set.prototype.add });
const close = how.startsWith("close"), leave = () => request("waveform", { steal: true }, () => tabs.shift());
const duration = { "shelf:long": 16000, [first]: 16000 }; let free = now, started;
function delayCleanup() { caches.keys = () => { delete caches.keys; return gate.promise; }; }
function read(_, { ref }) {
  calls.push(ref); free = Math.max(free, now) + (duration[ref] ?? 0);
  if (ref === first) { started ??= now; if (close) return new Promise(() => {}); }
  const wait = free - now;
  return new Promise(done => setTimeout(done, Math.min(wait, 10000), wait > 10000 ? timeout : bars()));
}
"""
    script = """
const preview = { preview: 2, late: 9.9 }[how], busy = how.endsWith("busy");
const waiting = busy || ["before", "after", "expired", "close-hidden"].includes(how);
if (preview) for (const ref of ["", first]) { await play("shelf:old", false, ref); await pass(1); }
if (how === "close") await play(first); else if (how === "cleanup") delayCleanup();
if (waiting) { await play(first); await pass(9.9); navigator.locks.request = delayLock(gate.promise, busy); }
if (busy) { navigator.locks.query = () => gate.promise.then(locks); caches.keys = () => gate.promise.then(() => [...caches]); }
tabs.push(await tab(2));
if (preview) { await play("shelf:old", false, first); await pass(preview - 1); await play(first, true); await pass(0.2); }
await play(first); navigator.locks.request = request;
if (how === "close") { await pass(8); await leave(); }
if (busy) { await pass(0.07); if (close) await leave(); await pass(0.16); gate.resolve(); await settled(); }
else if (waiting || how === "cleanup") {
  if (how === "expired") await pass(0.15);
  document.hidden = true; heard.visibilitychange.at(-1)(); await settled();
  if (close) await leave();
  if (how === "before" || how === "cleanup") gate.resolve([]); else setTimeout(gate.resolve, started + 10100 - now);
  await settled(); await pass((started + 10550 - now) / 1000); document.hidden = false; await play(first);
} else if (how === "hide") {
  show(false); await pass(1); await play(first, false, "shelf:withdrawn"); await pass(1); await play(first);
  await pass(8.5); await play(first); show(true); await pass(0.1); await play(first);
}
await pass((started + (how === "early" ? 9000 : 11000) - now) / 1000); await play(second); await pass(22);
if (how !== "early") await play(second); say(tabs.map(tab => tab.waveOf(second)?.count)); await play(first); if (how === "late") { await pass(11); tabs[0].hush(); await play(first); }
if (close) { await leave(); await pass(20); say((await locks()).held.length); tabs.push(await tab(3)); await play(first); }
say(calls);
"""
    one, two = "shelf:one", "shelf:two"
    for case in "together early preview late close hide cleanup before after expired busy close-hidden close-busy".split():
        result = ran(PAGE + DECK + f'const how = "{case}";' + worker + script)
        if case.startswith("close"):
            assert result == [[[1]], [0], [[one, two, one, one]]]
        else:
            prior = ["shelf:old"] if case in ("preview", "late") else []
            again = [one] if case == "late" else []
            assert result == [[[1, 1]], [[*prior, one, two, two, one, *again]]]
    revisit = """
duration[first] = 6000; const waiter = how.startsWith("wait"); if (how === "both") tabs.push(await tab(2));
const slowOpen = how === "new-slow"; let marks = 0;
if (slowOpen) caches.open = name => { caches.add(name); if (name.startsWith("waveform " + first + " ") && ++marks === 2) return gate.promise; };
await play(second); await pass(1); await play(second, false, "shelf:long"); await pass(8); await play(second, false, first); await pass(3);
if (waiter) tabs.push(await tab(2)); await play(second, false, first); await pass(waiter ? 10 : slowOpen ? 9.05 : 8);
await play(second); await pass(slowOpen ? 0.1 : 0.9); if (how.startsWith("new")) tabs.push(await tab(2));
await play(first, true); await pass(["sender", "wait", "new"].includes(how) ? 0.2 : 0.05); await play(first);
if (slowOpen) { await pass(0.1); gate.resolve(); } await pass(20); say(calls, tabs.map(tab => tab.waveOf(first)?.count));
"""
    for case in "sender wait playing both wait-now new new-now new-slow".split():
        result = ran(PAGE + DECK + f'const how = "{case}";' + worker + revisit)
        count = 1 if case in ("sender", "playing") else 2
        prior = [two, two] if case == "both" else [two]
        prior += ["shelf:long", one] + ([two] if case.startswith("wait") else [])
        assert result == [[prior + [one] * count, [1] * count]]
    interrupted = """
duration[second] = 5000; await play(first); await pass(1); await play(second);
await pass(19.5); await play(""); await pass(1); say([...caches].some(k => k.startsWith("waveform " + second + " ")));
delayCleanup(); await play(second); const interrupt = heard[how]?.at(-1);
if (how === "solo") { show(false); await pass(0.2); gate.resolve([...caches]); await pass(0.2); show(true); await play(second); }
else { tabs.push(await tab(2)); await play(second); document.hidden = how === "visibilitychange"; interrupt(); document.hidden = false; }
await pass(6); say(calls, tabs.at(-1).waveOf(second)?.count, caches.size);
"""
    for event in ("pagehide", "visibilitychange", "solo"):
        result = ran(PAGE + DECK + f'const how = "{event}";' + worker + interrupted)
        assert result == [[True], [[one, two, two], 1, 0]]
