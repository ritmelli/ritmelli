import pytest

from tools.ui_mirror_test import ran


@pytest.mark.timeout(20)
def test_back_on_the_same_stream_while_another_tab_has_the_turn() -> None:
    told = ran("""
const { ask, waveOf } = await import(process.argv[1] + "/pieces/visor/waves.js");
let release;
const turn = new Promise((done) => { release = done; });
const locks = { request: (name, options, take) => turn.then(() => take({ name })) };
Object.defineProperty(globalThis, "navigator", { value: { locks } });
const stream = "youtube:one";
const requests = [];
let ready = Infinity;
async function waveform(name, { ref }) {
  requests.push(ref);
  if (now < ready) return { ok: false, error: { key: "playback.no_waveform" } };
  return { ok: true, data: { columns: "AQID" } };
}
function play(ref) {
  const state = { playback: { track: { ref } } };
  ask({ mirror: { state, current: true }, send: waveform });
}
play(stream);
await pass(0.65);
play("shelf:two");
await pass(0.65);
play(stream);
await pass(0.3);
say(requests.length);
ready = now + 7000;
release();
await settled();
await pass(9);
say(requests, waveOf(stream)?.count);
""")
    assert told == [[0], [["youtube:one"] * 5, 1]]
