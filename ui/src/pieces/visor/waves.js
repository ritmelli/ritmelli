/**
 * The waveforms of the page, kept by ref. The page sends one waveform request at a time, and it never sends a second
 * request for a waveform still on the way. When its turn comes, it sends none for a track that is no longer on the deck
 * nor named, and it sends the one for a record of the shelf once the app reads no other file. The tabs of the pc take
 * turns through waves_worker.js, and share each reply. A page with no shared worker or no locks, as that of a phone
 * over http, asks by itself. A waveform kept for one of the refs a piece names serves the deck when that track goes on
 * air.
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
const AT_ONCE_MS = 100;
const SOON_MS = 500;
const SPREAD_MS = 1000;
const LOUD_SHARE = 0.05;
const UNFINISHED = "waves.unfinished";
const AMPLITUDE = Float32Array.from({ length: 256 }, (_, byte) => (byte ? 10 ** (byte / 85 - 3) : 0));

/** @typedef {ReturnType<typeof shaped>} Wave */

/** @type {Map<string, Wave>} */
const waves = new Map();
/** @type {Map<string, Promise<Wave | null>>} */
const waiting = new Map();
/** @type {Set<() => void>} */
const listeners = new Set();
let asking = Promise.resolve(noReply());
let shares = Boolean(globalThis.navigator?.locks);
/** @type {SharedWorker | null} */
let worker = null;
/**
 * The port of the last worker that knows the lock of the page.
 * @type {MessagePort | null}
 */
let port = null;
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
/** What unfinished() gives with the data of the site blocked. */
let ofPage = "";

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
 * The track of the last request of this browser that got no waveform: the app may still read its file. The app goes on
 * with a reading when the page loads again or closes, so the browser keeps it, and not the page alone.
 * @param {string} [ref] the track it is from now on
 */
function unfinished(ref) {
  try {
    if (ref !== undefined) localStorage.setItem(UNFINISHED, ref);
    return localStorage.getItem(UNFINISHED) ?? "";
  } catch {
    return (ofPage = ref ?? ofPage);
  }
}

/**
 * Asks the app for the waveform of ref, while the page wants it. The app reads one file at a time, and a request that
 * waits behind a long one times out with its own file unread. So a record of the shelf waits until the app is free:
 * asked for the waveform of no track, the app refuses it as soon as it reads nothing. When that times out, the page
 * goes on only behind the file of another track: what the app reads can be the record itself, for a page closed since
 * or for another browser, and it would be read again for nothing. Pages that do not share their waveforms hear the
 * refusal at the same moment, and the request of one would wait behind the reading of the other. So each looks again
 * after a time of its own, until the refusal comes at once. On a slow network soon is enough from the second time on,
 * and where it never does, the page asks after RETRIES refusals.
 * @param {Tools} tools
 * @param {string} ref
 */
async function request({ send, mirror }, ref) {
  const reply = async (its = ref) => {
    if (mirror.away || !mirror.current) hush();
    return isWanted(ref) ? alone(() => send("waveform", { ref: its })) : noReply();
  };
  const isShelf = ref.startsWith("shelf:");
  const ahead = unfinished();
  if (isShelf) unfinished(ahead || ref);
  for (let tries = 0; isShelf && tries < RETRIES;) {
    const since = performance.now();
    const got = await reply("");
    const isLate = !got.ok && got.error.key === "kernel.timeout";
    if (isNone(got) || (isLate && (!ahead || ahead === ref))) return got;
    if (performance.now() - since < (tries ? SOON_MS : AT_ONCE_MS)) break;
    if (!isLate) tries += 1;
    await new Promise((done) => setTimeout(done, SPREAD_MS * Math.random()));
  }
  if (isShelf) unfinished(ref);
  const got = await reply();
  unfinished(got.ok ? "" : unfinished() || ref);
  return got;
}

/**
 * @param {Tools} tools
 * @param {string} ref
 */
function fromPage(tools, ref) {
  asking = asking.then(() => request(tools, ref));
  return asking;
}

/**
 * The page asks by itself from now on, and first for what it still waits for.
 * @param {Tools} tools
 */
function withoutWorker(tools) {
  shares = false;
  for (const [ref, done] of unanswered) done(fromPage(tools, ref));
  unanswered.clear();
}

/**
 * A tab that crashes can take the worker with it: then a new one gets what this page still waits for. The constructor
 * throws where there is no shared worker, and in Firefox with the data of the site blocked. In Chrome with that data
 * blocked, the worker does not load and the lock is refused.
 * @param {Tools} tools
 */
function connect(tools) {
  try {
    worker = new SharedWorker(new URL("waves_worker.js", import.meta.url));
  } catch {
    return withoutWorker(tools);
  }
  const its = worker.port;
  worker.onerror = () => withoutWorker(tools);
  its.onmessage = async ({ data: { lock, ref, reply } }) => {
    if (lock) return navigator.locks.request(lock, () => connect(tools));
    const got = reply ?? await request(tools, ref);
    unanswered.get(ref)?.(got);
    unanswered.delete(ref);
    if (!reply) its.postMessage({ ref, reply: isNone(got) ? null : got });
  };
  const lock = crypto.randomUUID();
  navigator.locks.request(lock, () => {
    its.postMessage({ lock });
    for (const ref of unanswered.keys()) its.postMessage({ ref, wanted: true });
    port = its;
    return new Promise(() => {});
  }).catch(() => withoutWorker(tools));
}

/**
 * @param {Tools} tools
 * @param {string} ref
 * @returns {Promise<Reply>}
 */
function fromWorker(tools, ref) {
  /** @type {Promise<Reply>} */
  const reply = new Promise((done) => unanswered.set(ref, done));
  if (!worker) connect(tools);
  port?.postMessage({ ref, wanted: true });
  return reply;
}

/** Tells the worker what the page no longer wants. */
function leave() {
  for (const [ref, done] of unanswered) {
    if (isWanted(ref)) continue;
    port?.postMessage({ ref, wanted: false });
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
  const reply = shares ? fromWorker(tools, ref) : fromPage(tools, ref);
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
}
