/**
 * The waveforms of the page, kept by ref. The page sends one waveform request at a time, and it never sends a second
 * request for a waveform still on the way. A waveform kept for one of the refs a piece names serves the deck when that
 * track goes on air.
 * With Web Locks, tabs take turns for tracks still on screen. Waiters skip a shelf read if the sender closes or
 * times out. Hidden pages only take free turns. A fresh state after reconnect lets an unanswered request retry.
 * - ask(tools, ...refs) follows the track on the deck and keeps its waveform. It asks for the waveform of each of refs
 *   that the call before did not name, unless the page keeps it, and keeps the waveforms of refs until a call that does
 *   not name them. Once the track on the deck has started, it asks for its waveform. A record of the shelf, drawn whole
 *   from its file, is asked once, and not at all when the page kept its waveform when it came on the deck. Any other
 *   track is asked again on the deck to fill gaps after a jump back. Repeated failures stop retries until it leaves.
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
const instant = () => performance.timeOrigin + performance.now();
const LOUD_SHARE = 0.05;
const AMPLITUDE = Float32Array.from({ length: 256 }, (_, byte) => (byte ? 10 ** (byte / 85 - 3) : 0));

/** @typedef {ReturnType<typeof shaped>} Wave */

/** @type {Map<string, Wave>} */
const waves = new Map();
/** @type {Map<string, Promise<Wave | null>>} */
const waiting = new Map();
/** @type {Map<string, "attempted" | "unanswered" | `waveform ${string}` | {stale?: Promise<string[]>}>} */
const shelfVisits = new Map();
/** @type {Set<() => void>} */
const listeners = new Set();
/** @type {Promise<unknown>} */
let asking = Promise.resolve();
let lastState = page.state, reconnecting = false, connection = 0;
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

const wanted = (/** @type {string} */ ref) => ref === onDeck || named.has(ref);

function giveUp(/** @type {string} */ ref) {
  if (typeof shelfVisits.get(ref) === "string") shelfVisits.delete(ref);
  named.delete(ref);
  asked &&= ref !== onDeck;
}

/**
 * Serialize cleanup until the tab joins the shared record lock. An exclusive request tells holders to skip the read.
 * A busy tab's first lock and cache checks can run late. Only clear timeouts and departures older than its request.
 * @param {string} ref
 * @param {(mine: boolean) => Promise<Reply> | Reply} send
 * @returns {Promise<Reply>}
 */
async function inTurn(ref, send, before = asking) {
  const away = document.hidden, turn = new AbortController(), { signal } = turn;
  const options = away ? { ifAvailable: true } : { signal };
  const record = ref.startsWith("shelf:") ? `waveform ${ref}` : "", prior = shelfVisits.get(ref);
  const active = () => !signal.aborted && wanted(ref);
  const snapshot = async (at = instant()) => Promise.all([navigator.locks.query(), caches.keys()]).then(([{ held }, keys]) =>
    held?.some(lock => lock.name === record && lock.mode === "shared") ? [] :
      [...keys].filter(name => (Number(name.slice(record.length + 1)) || 0) <= at));
  const stale = prior ? typeof prior === "object" && prior.stale : record && snapshot().catch(() => []);
  let sent = false;
  const leave = () => {
    if (!sent && stale && document.hidden && active() && !shelfVisits.has(ref)) shelfVisits.set(ref, { stale });
    turn.abort(connection);
  };
  document.addEventListener("visibilitychange", () => document.hidden && !sent && leave(), { signal });
  addEventListener("pagehide", leave, { signal });
  const left = new Promise((done) => signal.addEventListener("abort", () => done(false)));
  const skip = (/** @type {string} */ name, marker = "") => navigator.locks.request(name, () =>
    marker && shelfVisits.get(ref) !== marker ? caches.delete(marker) : null).catch(noReply);
  const marked = async (clear = false) => {
    if (!active()) return;
    for (const name of await (clear && stale ? stale : caches.keys())) {
      if (!active()) return;
      if (!name.startsWith("waveform shelf:")) continue;
      const key = name.slice(0, name.lastIndexOf(" "));
      if (key === record && !clear) return true;
      if (key !== record && (clear || wanted(key.slice("waveform ".length)))) continue;
      if (key !== record) skip(key);
      await caches.delete(name);
    }
  };
  const take = () => navigator.locks.request("waveform", options, async (lock) => {
    if (!lock || !active()) return null;
    if (record) {
      const skipped = navigator.locks.query().then(({ pending }) =>
        pending?.some(({ name, mode }) => name === record && mode === "exclusive") || marked().catch(() => false));
      if (await Promise.race([skipped, left])) return noReply();
    }
    if (!active()) return null;
    const reply = send(true);
    sent = true;
    if (!shelfVisits.has(ref)) return reply;
    const mark = async (id = String(instant())) => {
      const name = /** @type {const} */ (`waveform ${ref} ${id}`);
      if (!signal.aborted) shelfVisits.set(ref, name);
      try { await caches.open(name); } catch { /* Web Locks still notify waiters. */ }
      return name;
    };
    signal.onabort = () => mark();
    const marker = await mark(crypto.getRandomValues(new Uint32Array(4)).join("-")), got = await reply;
    signal.onabort = null;
    const remove = async (name = marker) => { try { await caches.delete(name); } catch { /* No Cache Storage. */ } };
    if (!got.ok && got.error.key === TIMEOUT && shelfVisits.get(ref) === marker) {
      const timeout = await mark();
      if (shelfVisits.get(ref) === timeout) skip(record, timeout);
      else await remove(timeout);
    }
    await remove();
    return got;
  });
  try {
    const next = () => Promise.race([before, left]).then(() => signal.aborted ? null : take());
    const join = () => {
      shelfVisits.set(ref, "attempted");
      return navigator.locks.request(record, { ...options, mode: "shared" }, (lock) => lock && next());
    };
    const start = () => navigator.locks.request(`cleanup ${record}`, options, async (lock) => {
      if (!lock) return null;
      await navigator.locks.request(record, { ifAvailable: true },
        (free) => free && Promise.race([marked(true), left])).catch(noReply);
      return active() ? { reply: join() } : null;
    }).then((entry) => entry?.reply);
    const got = await (!record ? next() : stale ? start() : join());
    if (got) return got;
    leave();
  } catch {
    await Promise.race([before, left]);
    if (!sent && !signal.aborted) return send(true);
  } finally { turn.abort(connection); }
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
  if (shelfVisits.has(ref) && (document.hidden || typeof shelfVisits.get(ref) === "string")) return Promise.resolve(null);
  const shelf = ref.startsWith("shelf:");
  let sentOn = -1;
  const reply = inTurn(ref, (mine) => {
    const started = ref === onDeck && !tools.mirror.state.playback?.starting;
    if (mine && !reconnecting && !tools.mirror.away && tools.mirror.current && (started || named.has(ref))) {
      sentOn = connection;
      if (shelf) shelfVisits.set(ref, "attempted"); // A queued turn can serve a later visit.
      return alone(() => tools.send("waveform", { ref }));
    }
    if (mine || !document.hidden || !shelf || !wanted(ref)) giveUp(ref);
    else if (shelfVisits.get(ref) === "attempted") shelfVisits.set(ref, {});
    return noReply();
  });
  asking = Promise.all([asking, reply]).then(() => {});
  const wave = reply.then((got) => {
    waiting.delete(ref);
    if (shelf && !got.ok) {
      if (!shelfVisits.has(ref)) {
        if (named.has(ref) || (ref === onDeck && asked)) waveform(tools, ref);
      } else if (sentOn >= 0 && got.error.key !== TIMEOUT) {
        shelfVisits.delete(ref);
        if (got.error.key !== NO_REPLY) return null;
        if (sentOn === connection) shelfVisits.set(ref, "unanswered");
        else waveform(tools, ref);
      }
    }
    if (!got.ok) return null;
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
    if (ref !== onDeck || ref.startsWith("shelf:")) return;
    // A hidden PC page can miss a free turn without getting another state before the download replaces the stream.
    if (atStart !== visit || (!asked && (!document.hidden || tools.mirror.away))) return;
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
  if (!document.hidden) for (const [each, state] of shelfVisits) if (typeof state === "object") giveUp(each);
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
  for (const kept of [waves, shelfVisits]) for (const each of kept.keys()) if (!wanted(each)) kept.delete(each);
}

export function hush() {
  clearTimeout(again);
  shelfVisits.clear();
  [onDeck, ofStream, named] = ["", null, new Set()];
}
