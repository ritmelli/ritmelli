/**
 * The waveforms of the page, kept by ref. The page sends one waveform request at a time, and it never sends a second
 * request for a waveform still on the way. When its turn comes, it sends none for a track that is no longer on the deck
 * nor named. The tabs of the pc take turns through waves_worker.js, and share each reply. A phone does not need it, as
 * only its tab in view asks, and a browser with no shared worker does without. A waveform kept for one of the refs a
 * piece names serves the deck when that track goes on air.
 * - ask(tools, ...refs) follows the track on the deck and keeps its waveform. It asks for the waveform of each of refs
 *   that the call before did not name, unless the page keeps it, and keeps the waveforms of refs until a call that does
 *   not name them. Once the track on the deck has started, it asks for its waveform. A record of the shelf, drawn whole
 *   from its file, is asked once, and not at all when the page kept its waveform when it came on the deck. Any other
 *   track is asked again every 2 s for as long as it stays on the deck, whether its waveform grew or not: the deck
 *   reads its stream, and a jump back fills what a jump ahead skipped. After a failure, it is asked again every 2 s up
 *   to five times in a row, and then no more while it stays on the deck. A record whose request had no reply, as when
 *   the connection drops, is asked again at the next change of the mirror.
 * - hush() stops following the track on the deck and names no ref, so nothing is asked, and no reply is kept, until the
 *   next ask. So does a request whose turn comes with the page away, or with mirror.current false.
 * - waveOf(ref) gives the waveform kept for ref, or null. For a record that ask saw replace its own stream on the
 *   deck, and has followed since, it gives the last waveform of the stream until the one of the file is kept.
 * - isKept(ref) says whether the page keeps the waveform of ref itself: the one of its stream does not count.
 * - onWave(fn): fn runs after each waveform kept. One that throws stops neither the others nor the next request.
 * - loudestOf(bytes, i) gives the byte of the loudest band of column i, which sets how tall the visor draws it.
 */

import { alone } from "../../presses.js";
import { NO_REPLY, noReply } from "../../send.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

/** The seconds of the track in a column of a waveform. */
export const STEP_S = 1 / 30;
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
let asking = Promise.resolve(noReply());
/** @type {SharedWorker | null} */
let worker = null;
let shares = "SharedWorker" in globalThis && "locks" in navigator;
/** @type {Map<string, (reply: Reply | Promise<Reply>) => void>} */
const unanswered = new Map();
let onDeck = "";
/** Counts the times a track came on the deck: the same one can come back with its request still on the way. */
let visit = 0;
/** @type {Wave | null} */
let ofStream = null;
/** @type {Set<string>} */
let named = new Set();
let asked = false;
let retries = 0;
let again = 0;

/** @param {string} columns */
function shaped(columns) {
  const bytes = Uint8Array.from(atob(columns), (letter) => letter.charCodeAt(0));
  const count = Math.floor(bytes.length / 3);
  const loudest = new Uint32Array(256);
  for (let i = 0; i < count; i++) loudest[loudestOf(bytes, i)]++;
  let top = 255;
  for (let sum = 0; top > 0 && sum < count * LOUD_SHARE; top--) sum += loudest[top];
  const ceiling = Math.max(AMPLITUDE[top], 1e-3);
  return { bytes, count, height: AMPLITUDE.map((amplitude) => Math.min(1, amplitude / ceiling) ** 0.8) };
}

/**
 * @param {Uint8Array} bytes
 * @param {number} i
 */
export function loudestOf(bytes, i) {
  return Math.max(bytes[3 * i], bytes[3 * i + 1], bytes[3 * i + 2]);
}

/** @param {string} ref */
export function waveOf(ref) {
  return waves.get(ref) ?? (ref === onDeck ? ofStream : null);
}

/** @param {string} ref */
export function isKept(ref) {
  return waves.has(ref);
}

/** @param {() => void} fn */
export function onWave(fn) {
  listeners.add(fn);
}

/** @param {string} ref */
const isWanted = (ref) => ref === onDeck || named.has(ref);

/** @param {Reply} reply */
const isNone = (reply) => !reply.ok && reply.error.key === NO_REPLY;

/**
 * @param {Tools} tools
 * @param {string} ref
 */
function fromPage({ send, mirror }, ref) {
  asking = asking.then(() => {
    if (mirror.away || !mirror.current) hush();
    return isWanted(ref) ? alone(() => send("waveform", { ref })) : noReply();
  });
  return asking;
}

/**
 * A browser that blocks the data of the site refuses the lock and does not load the worker: the page asks by itself.
 * @param {Tools} tools
 */
function connected(tools) {
  const made = new SharedWorker(new URL("waves_worker.js", import.meta.url));
  made.onerror = () => {
    shares = false;
    for (const [ref, done] of unanswered) done(fromPage(tools, ref));
    unanswered.clear();
  };
  made.port.onmessage = async ({ data: { lock, ref, reply } }) => {
    if (lock) return navigator.locks.request(lock, () => reconnect(tools));
    const got = reply ?? (unanswered.has(ref) ? await alone(() => tools.send("waveform", { ref })) : noReply());
    unanswered.get(ref)?.(got);
    unanswered.delete(ref);
    if (!reply) made.port.postMessage({ ref, reply: isNone(got) ? null : got });
  };
  const lock = crypto.randomUUID();
  navigator.locks.request(lock, () => {
    made.port.postMessage({ lock });
    return new Promise(() => {});
  }).catch(() => {});
  return made;
}

/**
 * A tab that crashes can take the worker with it: a new one gets what this page still waits for.
 * @param {Tools} tools
 */
function reconnect(tools) {
  worker = connected(tools);
  for (const ref of unanswered.keys()) worker.port.postMessage({ ref, wanted: true });
}

/**
 * @param {Tools} tools
 * @param {string} ref
 * @returns {Promise<Reply>}
 */
function fromWorker(tools, ref) {
  worker ??= connected(tools);
  worker.port.postMessage({ ref, wanted: true });
  return new Promise((done) => unanswered.set(ref, done));
}

/** Tells the worker what the page no longer wants. */
function leave() {
  for (const [ref, done] of unanswered) {
    if (isWanted(ref)) continue;
    worker?.port.postMessage({ ref, wanted: false });
    unanswered.delete(ref);
    done(noReply());
  }
}

/**
 * The waveform of ref, or null when it was refused or had no reply. It is kept while ref is on the deck or named.
 * @param {Tools} tools
 * @param {string} ref
 */
function waveform(tools, ref) {
  const pending = waiting.get(ref);
  if (pending) return pending;
  const reply = shares && tools.mirror.role === "pc" ? fromWorker(tools, ref) : fromPage(tools, ref);
  const wave = reply.then((got) => {
    waiting.delete(ref);
    if (!got.ok) {
      if (ref === onDeck && ref.startsWith("shelf:") && isNone(got)) asked = false;
      return null;
    }
    const shape = shaped(/** @type {{columns: string}} */ (got.data).columns);
    if (isWanted(ref)) {
      waves.set(ref, shape);
      for (const fn of listeners) queueMicrotask(fn);
    }
    return shape;
  });
  waiting.set(ref, wave);
  return wave;
}

/**
 * @param {Tools} tools
 * @param {string} ref
 * @param {number} its
 */
function follow(tools, ref, its) {
  waveform(tools, ref).then((wave) => {
    if (its !== visit || ref.startsWith("shelf:")) return;
    if (wave) retries = 0;
    else if (++retries > RETRIES) return;
    again = setTimeout(follow, AGAIN_MS, tools, ref, its);
  });
}

/**
 * @param {Tools} tools
 * @param {...string} refs
 */
export function ask(tools, ...refs) {
  const { playback: deck, library } = tools.mirror.state;
  const ref = deck?.track?.ref ?? "";
  if (ref !== onDeck) {
    clearTimeout(again);
    visit += 1;
    const brought = library?.downloads.some((each) => each.id === onDeck && `shelf:${each.record_id}` === ref);
    ofStream = brought ? waveOf(onDeck) : null;
    [onDeck, asked, retries] = [ref, ref.startsWith("shelf:") && waves.has(ref), 0];
  }
  if (ref && !asked && !deck?.starting) {
    asked = true;
    follow(tools, ref, visit);
  }
  const before = named;
  named = new Set(refs.filter(Boolean));
  for (const each of named) if (!before.has(each) && !waves.has(each)) waveform(tools, each);
  for (const each of waves.keys()) if (!isWanted(each)) waves.delete(each);
  leave();
}

export function hush() {
  clearTimeout(again);
  visit += 1;
  [onDeck, ofStream, named] = ["", null, new Set()];
  leave();
}
