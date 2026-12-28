/**
 * The waveforms of the page, kept by ref. The page sends one waveform request at a time, and it never sends a second
 * request for a waveform still on the way. A waveform kept for one of the refs a piece names serves the deck when that
 * track goes on air.
 * Tabs with Web Locks take turns and skip tracks no longer on screen. Tabs waiting for the same shelf record skip
 * a second read if the sender closes or times out. A hidden page gives up its place and tries only for a free turn.
 * After a missing reply, the first state of a new connection lets the page ask again.
 * - ask(tools, ...refs) follows the track on the deck and keeps its waveform. It asks for the waveform of each of refs
 *   that the call before did not name, unless the page keeps it, and keeps the waveforms of refs until a call that does
 *   not name them. Once the track on the deck has started, it asks for its waveform. A record of the shelf, drawn whole
 *   from its file, is asked once, and not at all when the page kept its waveform when it came on the deck. Any other
 *   track is polled every AGAIN_MS while on the deck. A jump back fills what a jump ahead skipped in its stream.
 *   After a failure the page tries up to RETRIES more times in a row.
 * - hush() stops following the track on the deck and names no ref, so nothing is asked, and no reply is kept, until the
 *   next ask.
 * - waveOf(ref) gives the waveform kept for ref, or null. For a record that ask saw replace its own stream on the
 *   deck, and has followed since, it gives the last waveform of the stream until the one of the file is kept.
 * - isKept(ref) says whether the page keeps the waveform of ref itself: the one of its stream does not count.
 * - onWave(fn): fn runs after each waveform kept. One that throws stops neither the others nor the next request.
 * - loudestOf(bytes, i) gives the byte of the loudest band of column i, which sets how tall the visor draws it.
 */

import { mirror as page } from "../../mirror.js";
import { alone } from "../../presses.js";
import { NO_REPLY, noReply } from "../../send.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

/** The seconds of the track in a column of a waveform. */
export const STEP_S = 1 / 30;
const AGAIN_MS = 2000;
const RETRIES = 5;
const TIMEOUT = "kernel.timeout";
const LOUD_SHARE = 0.05;
const AMPLITUDE = Float32Array.from({ length: 256 }, (_, byte) => (byte ? 10 ** (byte / 85 - 3) : 0));

/** @typedef {ReturnType<typeof shaped>} Wave */

/** @type {Map<string, Wave>} */
const waves = new Map();
/** @type {Map<string, Promise<Wave | null>>} */
const waiting = new Map();
/** @type {Map<string, "attempted" | "unanswered" | "hidden">} */
const shelfVisits = new Map();
/** @type {Set<() => void>} */
const listeners = new Set();
/** @type {Promise<unknown>} */
let asking = Promise.resolve();
let lastState = page.state;
let reconnecting = false;
let connection = 0;
let onDeck = "";
let visit = 0;
/** @type {Wave | null} */
let ofStream = null;
/** @type {Set<string>} */
let named = new Set();
let asked = false;
let retries = 0;
let again = 0;

// Offline, open and caps all announce the old state. A state event replaces it even at the same revision.
page.subscribe(() => {
  if (reconnecting && page.state !== lastState) {
    connection++;
    for (const [ref, state] of shelfVisits) if (state === "unanswered") giveUp(ref);
  }
  reconnecting = page.state === lastState;
  lastState = page.state;
});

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
function wanted(ref) {
  return ref === onDeck || named.has(ref);
}

/** @param {string} ref */
function giveUp(ref) {
  if (shelfVisits.get(ref) !== "hidden") shelfVisits.delete(ref);
  named.delete(ref);
  asked &&= ref !== onDeck;
}

/**
 * Queue a shared record lock right away. An exclusive request tells current holders to skip a duplicate read.
 * If the sender closes, the next turn announces the skip unless all holders have left.
 * @param {string} ref
 * @param {(mine: boolean) => Promise<Reply> | Reply} send
 * @returns {Promise<Reply>}
 */
async function inTurn(ref, send, before = asking) {
  const away = document.hidden;
  const turn = new AbortController();
  const { signal } = turn;
  const leave = () => turn.abort(connection);
  document.addEventListener("visibilitychange", () => document.hidden && leave(), { signal });
  addEventListener("pagehide", leave, { signal });
  const options = away ? { ifAvailable: true } : { signal };
  const record = ref.startsWith("shelf:") ? `waveform ${ref}` : "";
  const fresh = !shelfVisits.has(ref);
  if (record) shelfVisits.set(ref, "attempted");
  const left = new Promise((done) => signal.addEventListener("abort", () => done(false)));
  const skip = (name = record) => navigator.locks.request(name, () => {}).catch(noReply);
  // Keep the marker after a timeout for tabs that gave up their place. Only a fresh visit clears it before asking.
  const marker = async (/** @type {"check" | "start" | "clear"} */ action = "clear") => {
    try {
      if (action === "start") await caches.open(record);
      else if (action === "clear") await caches.delete(record);
      else for (const name of await caches.keys()) {
        if (name.startsWith("waveform shelf:") && (name === record || await caches.delete(name))) skip(name);
      }
    } catch { return; }
  };
  const take = () => navigator.locks.request("waveform", options, async (lock) => {
    if (!lock) return null;
    if (record) {
      await marker("check");
      const skipped = navigator.locks.query().then(({ pending }) =>
        pending?.some(({ name, mode }) => name === record && mode === "exclusive"));
      if (await Promise.race([skipped, left])) return noReply();
    }
    if (signal.aborted) return null;
    if (record) await marker("start");
    const reply = signal.aborted ? null : send(true);
    leave();
    const got = await reply;
    if (record && got && !got.ok && got.error.key === TIMEOUT) skip();
    else if (record) await marker();
    return got;
  });
  try {
    if (record && fresh) {
      const cleanup = navigator.locks.request(record, { ifAvailable: true }, (lock) => lock && marker()).catch(noReply);
      if (away) await cleanup;
    }
    const next = () => Promise.race([before, left]).then(() => signal.aborted ? null : take());
    const got = record
      ? await navigator.locks.request(record, { ...options, mode: "shared" }, (lock) => lock && next())
      : await next();
    if (got) return got;
  } catch {
    await Promise.race([before, left]);
    if (!signal.aborted) return send(true);
  } finally {
    leave();
  }
  const back = !document.hidden && (away || signal.reason !== connection);
  return back && wanted(ref) ? inTurn(ref, send, before) : send(false);
}

/**
 * The waveform of ref, or null when it was refused or had no reply. It is kept while ref is on the deck or named.
 * @param {Tools} tools
 * @param {string} ref
 */
function waveform(tools, ref) {
  const pending = waiting.get(ref);
  if (pending) return pending;
  if (shelfVisits.has(ref) && (document.hidden || shelfVisits.get(ref) !== "hidden")) return Promise.resolve(null);
  const shelf = ref.startsWith("shelf:");
  const { send, mirror } = tools;
  let sentOn = -1;
  const reply = inTurn(ref, (mine) => {
    const started = ref === onDeck && !mirror.state.playback?.starting;
    if (mine && !reconnecting && !mirror.away && mirror.current && (started || named.has(ref))) {
      sentOn = connection;
      // A turn queued on an earlier visit can start the read for this one.
      if (shelf) shelfVisits.set(ref, "attempted");
      return alone(() => send("waveform", { ref }));
    }
    if (!mine && document.hidden && shelfVisits.has(ref)) shelfVisits.set(ref, "hidden");
    else giveUp(ref);
    return noReply();
  });
  asking = Promise.all([asking, reply]).then(() => {});
  const wave = reply.then((got) => {
    waiting.delete(ref);
    if (!got.ok) {
      if (!shelf) return null;
      if (!shelfVisits.has(ref)) {
        if (named.has(ref) || (ref === onDeck && asked)) waveform(tools, ref);
      } else if (sentOn >= 0 && got.error.key !== TIMEOUT) {
        shelfVisits.delete(ref);
        if (got.error.key !== NO_REPLY) return null;
        if (sentOn === connection) shelfVisits.set(ref, "unanswered");
        else waveform(tools, ref);
      }
      return null;
    }
    const shape = shaped(/** @type {{columns: string}} */ (got.data).columns);
    if (wanted(ref)) {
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
 */
function follow(tools, ref) {
  const atStart = visit;
  asked = true;
  if (ref.startsWith("shelf:") && waves.has(ref)) return;
  waveform(tools, ref).then((wave) => {
    if (atStart !== visit || ref !== onDeck || ref.startsWith("shelf:")) return;
    // A hidden PC page can miss a free turn without getting another state before the download replaces the stream.
    if (!asked && (!document.hidden || tools.mirror.away)) return;
    if (wave) retries = 0;
    else if (++retries > RETRIES) return;
    again = setTimeout(follow, AGAIN_MS, tools, ref);
  });
}

/**
 * @param {Tools} tools
 * @param {...string} refs
 */
export function ask(tools, ...refs) {
  if (!tools.mirror.online || reconnecting) return;
  if (!document.hidden) for (const [each, state] of shelfVisits) if (state === "hidden") giveUp(each);
  const { playback: deck, library } = tools.mirror.state;
  const ref = deck?.track?.ref ?? "";
  if (ref !== onDeck) {
    visit++;
    clearTimeout(again);
    const brought = library?.downloads.some((each) => each.id === onDeck && `shelf:${each.record_id}` === ref);
    ofStream = brought ? waveOf(onDeck) : null;
    [onDeck, asked, retries] = [ref, false, 0];
  }
  if (ref && !asked && !deck?.starting) {
    clearTimeout(again);
    follow(tools, ref);
  }
  const before = named;
  named = new Set(refs.filter(Boolean));
  for (const each of named) if (!before.has(each) && !waves.has(each)) waveform(tools, each);
  for (const each of waves.keys()) if (!wanted(each)) waves.delete(each);
  for (const each of shelfVisits.keys()) if (!wanted(each)) shelfVisits.delete(each);
}

export function hush() {
  clearTimeout(again);
  shelfVisits.clear();
  [onDeck, ofStream, named] = ["", null, new Set()];
}
