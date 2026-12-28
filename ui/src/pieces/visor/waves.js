/**
 * The waveforms of the page, kept by ref. The page sends one waveform request at a time, and it never sends a second
 * request for a waveform still on the way. The tabs of one browser take turns, so they have one request on the way
 * between them, except where the browser gives the page no locks: at the network address, as on a phone, or with its
 * site data blocked. A request whose turn comes with its track neither on the deck nor named is not sent. A waveform
 * kept for one of the refs a piece names serves the deck when that track goes on air.
 * - ask(tools, ...refs) follows the track on the deck and keeps its waveform. It asks for the waveform of each of refs
 *   that the call before did not name, unless the page keeps it, and keeps the waveforms of refs until a call that does
 *   not name them. Once the track on the deck has started, it asks for its waveform. A record of the shelf, drawn whole
 *   from its file, is asked once unless the page already has its waveform. Tabs already waiting for the same
 *   record share a timeout, since the worker can still be reading it. If there is no reply, the page can try
 *   again on the first state of a new connection. Any other track is asked again after AGAIN_MS even when its waveform
 *   did not grow. The deck reads its stream, and a jump back fills what a jump ahead skipped. After a failure the
 *   page tries up to RETRIES more times in a row while the track stays on the deck.
 *   A page out of view gives up its place in line, keeps the waveforms it has and can try again on the next ask.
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
const LOUD_SHARE = 0.05;
const AMPLITUDE = Float32Array.from({ length: 256 }, (_, byte) => (byte ? 10 ** (byte / 85 - 3) : 0));

/** @typedef {ReturnType<typeof shaped>} Wave */

/** @type {Map<string, Wave>} */
const waves = new Map();
/** @type {Map<string, Promise<Wave | null>>} */
const waiting = new Map();
/** @type {Set<string>} */
const unanswered = new Set();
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
  const wasReconnecting = reconnecting;
  reconnecting = page.state === lastState;
  lastState = page.state;
  if (wasReconnecting && !reconnecting) {
    connection++;
    for (const ref of unanswered) giveUp(ref);
    unanswered.clear();
  }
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

/**
 * Whether ref is on the deck or named.
 * @param {string} ref
 */
function wanted(ref) {
  return ref === onDeck || named.has(ref);
}

/** @param {string} ref */
function giveUp(ref) {
  named.delete(ref);
  asked &&= ref !== onDeck;
}

/**
 * A tab holds a shared lock for a shelf record while waiting for and taking its turn. A timeout queues an exclusive
 * lock for that record. The other holders see it pending and skip the same read. Once they leave, it clears itself.
 * A page out of view tries only for a free turn. Hiding or leaving cancels a wait but lets a read finish.
 * @param {string} ref
 * @param {(mine: boolean) => Promise<Reply> | Reply} send
 * @returns {Promise<Reply>}
 */
async function inTurn(ref, send) {
  const away = document.hidden;
  const turn = new AbortController();
  const { signal } = turn;
  if (!away) {
    document.addEventListener("visibilitychange", () => {
      if (document.hidden) turn.abort();
    }, { signal });
    addEventListener("pagehide", () => turn.abort(), { signal });
  }
  const options = away ? { ifAvailable: true } : { signal };
  const record = ref.startsWith("shelf:") ? `waveform ${ref}` : "";
  const take = () => navigator.locks.request("waveform", options, async (lock) => {
    if (!lock) return null;
    if (record) {
      const { pending } = await navigator.locks.query();
      if (pending?.some(({ name, mode }) => name === record && mode === "exclusive")) return noReply();
    }
    const mine = away || (!signal.aborted && !document.hidden);
    turn.abort();
    const got = await send(mine);
    if (record && !got.ok && got.error.key === "kernel.timeout") {
      navigator.locks.request(record, () => {}).catch(noReply);
    }
    return got;
  });
  try {
    const got = record
      ? await navigator.locks.request(record, { ...options, mode: "shared" }, (lock) => lock && take())
      : await take();
    return got ?? (document.hidden ? send(false) : inTurn(ref, send));
  } catch {
    return send(!signal.aborted);
  } finally {
    turn.abort();
  }
}

/**
 * The waveform of ref, or null when its request was not sent, was refused or had no reply. It is kept while ref is on
 * the deck or named.
 * @param {Tools} tools
 * @param {string} ref
 */
function waveform(tools, ref) {
  const pending = waiting.get(ref);
  if (pending) return pending;
  const { send, mirror } = tools;
  let sentOn = -1;
  const reply = asking.then(() => inTurn(ref, (mine) => {
    const started = ref === onDeck && !mirror.state.playback?.starting;
    if (mine && !reconnecting && !mirror.away && mirror.current && (started || named.has(ref))) {
      sentOn = connection;
      unanswered.delete(ref);
      return alone(() => send("waveform", { ref }));
    }
    giveUp(ref);
    return noReply();
  }));
  asking = reply;
  const wave = reply.then((got) => {
    waiting.delete(ref);
    if (!got.ok) {
      if (sentOn >= 0 && ref.startsWith("shelf:") && got.error.key === NO_REPLY && wanted(ref)) {
        if (sentOn === connection) unanswered.add(ref);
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
  waveform(tools, ref).then((wave) => {
    if (atStart !== visit || ref !== onDeck || !asked || ref.startsWith("shelf:")) return;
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
  const { online, state } = tools.mirror;
  if (!online || reconnecting) return;
  const { playback: deck, library } = state;
  const ref = deck?.track?.ref ?? "";
  if (ref !== onDeck) {
    visit++;
    clearTimeout(again);
    const brought = library?.downloads.some((each) => each.id === onDeck && `shelf:${each.record_id}` === ref);
    ofStream = brought ? waveOf(onDeck) : null;
    [onDeck, asked, retries] = [ref, false, 0];
  }
  if (ref && !asked && !deck?.starting) {
    asked = true;
    if (!ref.startsWith("shelf:") || !waves.has(ref)) follow(tools, ref);
  }
  const before = named;
  named = new Set(refs.filter(Boolean));
  for (const each of named) if (!before.has(each) && !waves.has(each)) waveform(tools, each);
  for (const each of waves.keys()) if (!wanted(each)) waves.delete(each);
  for (const each of unanswered) if (!wanted(each)) unanswered.delete(each);
}

export function hush() {
  clearTimeout(again);
  unanswered.clear();
  [onDeck, ofStream, named] = ["", null, new Set()];
}
