/**
 * The waveforms of the page, kept by ref. A newer waveform request drops the one still waiting, so the page sends one at
 * a time, and it never sends a second request for a waveform still on the way. A waveform kept for one of the refs a
 * piece names serves the deck when that track goes on air.
 * - ask(tools, ...refs) follows the track on the deck and keeps its waveform. It asks for the waveform of each of refs
 *   that the call before did not name, unless the page keeps it, and keeps the waveforms of refs until a call that does
 *   not name them. Once the track on the deck has started, it asks for its waveform, unless the page kept it when the
 *   track came on the deck: again every 2 s while the waveform grows and falls short of the end of the track, as the
 *   deck reads its stream, and up to five times every 2 s after a failure, but for a record of the shelf, drawn whole
 *   from its file.
 * - askAgain(tools) asks again in 2 s for the waveform of the track on the deck when it stopped growing short of the
 *   end: call it once the deck plays near the end of what is drawn.
 * - waveOf(ref) gives the waveform kept for ref, or null.
 * - onWave(fn): fn runs after each waveform kept.
 */

/** @import { Tools } from "../../main.js" */

/** The seconds of the track in a column of a waveform. */
export const STEP_S = 1 / 30;
const WHOLE_S = 1;
const AGAIN_MS = 2000;
const RETRIES = 5;
const LOUD_SHARE = 0.05;
const AMPLITUDE = Float32Array.from({ length: 256 }, (_, byte) => (byte ? 10 ** (byte / 85 - 3) : 0));

/** @typedef {ReturnType<typeof shaped>} Wave */

/** @type {Map<string, Wave>} */
const waves = new Map();
/** @type {Map<string, Promise<Wave | null>>} */
const waiting = new Map();
/** @type {Set<() => void>} */
const listeners = new Set();
/** @type {Promise<unknown>} */
let asking = Promise.resolve();
let onDeck = "";
/** @type {Set<string>} */
let named = new Set();
let asked = false;
let retries = 0;
let stalled = false;
let again = 0;

/** @param {string} columns */
function shaped(columns) {
  const bytes = Uint8Array.from(atob(columns), (letter) => letter.charCodeAt(0));
  const count = Math.floor(bytes.length / 3);
  const loudest = new Uint32Array(256);
  for (let i = 0; i < count; i++) loudest[Math.max(bytes[3 * i], bytes[3 * i + 1], bytes[3 * i + 2])]++;
  let top = 255;
  for (let sum = 0; top > 0 && sum < count * LOUD_SHARE; top--) sum += loudest[top];
  const ceiling = Math.max(AMPLITUDE[top], 1e-3);
  return { bytes, count, height: AMPLITUDE.map((amplitude) => Math.min(1, amplitude / ceiling) ** 0.8) };
}

/** @param {string} ref */
export function waveOf(ref) {
  return waves.get(ref) ?? null;
}

/** @param {() => void} fn */
export function onWave(fn) {
  listeners.add(fn);
}

/**
 * The waveform of ref, or null when it was refused or had no reply. It is kept while ref is on the deck or named.
 * @param {Tools["send"]} send
 * @param {string} ref
 */
function waveform(send, ref) {
  const pending = waiting.get(ref);
  if (pending) return pending;
  const reply = asking.then(() => send("waveform", { ref }));
  asking = reply;
  const wave = reply.then((got) => {
    waiting.delete(ref);
    if (!got.ok) return null;
    const shape = shaped(/** @type {{columns: string}} */ (got.data).columns);
    if (ref === onDeck || named.has(ref)) {
      waves.set(ref, shape);
      for (const fn of listeners) fn();
    }
    return shape;
  });
  waiting.set(ref, wave);
  return wave;
}

/**
 * @param {Tools} tools
 * @param {string} ref
 */
function follow(tools, ref) {
  const had = waveOf(ref)?.count ?? 0;
  waveform(tools.send, ref).then((wave) => {
    if (ref !== onDeck) return;
    if (!wave) {
      if (retries < RETRIES && !ref.startsWith("shelf:")) {
        retries++;
        again = setTimeout(follow, AGAIN_MS, tools, ref);
      }
      return;
    }
    retries = 0;
    const short = wave.count * STEP_S < (tools.mirror.state.playback?.track?.duration || Infinity) - WHOLE_S;
    if (wave.count > had && short) again = setTimeout(follow, AGAIN_MS, tools, ref);
    else stalled = short && !ref.startsWith("shelf:");
  });
}

/**
 * @param {Tools} tools
 * @param {...string} refs
 */
export function ask(tools, ...refs) {
  const deck = tools.mirror.state.playback;
  const ref = deck?.track?.ref ?? "";
  if (ref !== onDeck) {
    clearTimeout(again);
    const kept = waves.has(ref);
    [onDeck, asked, retries, stalled] = [ref, kept, 0, kept && !ref.startsWith("shelf:")];
  }
  if (ref && !asked && !deck?.starting) {
    asked = true;
    follow(tools, ref);
  }
  const before = named;
  named = new Set(refs.filter(Boolean));
  for (const each of named) if (!before.has(each) && !waves.has(each)) waveform(tools.send, each);
  for (const each of waves.keys()) if (each !== onDeck && !named.has(each)) waves.delete(each);
}

/** @param {Tools} tools */
export function askAgain(tools) {
  if (!stalled) return;
  stalled = false;
  again = setTimeout(follow, AGAIN_MS, tools, onDeck);
}
