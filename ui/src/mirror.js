/**
 * The mirror: the copy of the state on the page, that every piece reads.
 *
 * A piece is ui/src/pieces/<piece>/piece.js, with its piece.css, and its texts.toml when it shows text. It exports
 * mount(root, {send, mirror, t}), and its layout in ui/src/layouts/ calls it in its place. The ambient, behind every
 * layout, mounts itself when ui/src/main.js imports it, before the first state can come.
 * - mirror.role: "pc", "phone", "public" or "remote", from the caps event that opens each connection; null before the
 *   first.
 * - mirror.caps: the commands this role may send. Show no control whose command is not in it, and read it in each draw,
 *   not in mount.
 * - mirror.state: the slices this role sees. A slice is missing before the first state and when this role sees no field
 *   of it, and so is a field this role does not see: check before you read. tsc asks for the check of a field only when
 *   the phone does not see it.
 * - mirror.rev: the revision of that state; -1 before the first one.
 * - mirror.online: false once the app has been out of reach for 2.5 s with the page in view.
 * - mirror.subscribe(fn): fn runs after each change of any of these.
 * - mirror.meter: the last meter of the sound, or null before the first one and with no sound. It is not
 *   state: frame is the frame of the sound it was read at, and seconds the second of the deck at that frame. aired is
 *   the frame its track came on air at, the frame of the anchor of a start or a handover: past the frame of the anchor
 *   in the state, the meter reads a track the state does not show yet. out_seconds is the second the outgoing track
 *   was at in the last handover.
 * - mirror.hear(fn): fn runs after each new meter, and subscribe does not.
 *
 * When a layout moves, measures or listens to parts of a piece, mount returns them in an object, as in
 * const { text, outgoingCover } = hero(places.hero, tools). The layout never looks for a part by a class or an id that
 * the piece writes in its markup, and the lint refuses such a lookup. A part that mount does not use itself comes from
 * partOf of ui/src/pieces/part.js, which throws when the markup lacks it. What a layout asks about a click is a
 * function the piece exports, such as playsRow of ui/src/pieces/queue/piece.js.
 *
 * Draw once in mount, then again in fn. Read the mirror and never write it: each field is frozen, so a write throws,
 * a nested one too, and tsc refuses an assignment or a push before the page runs.
 * Send only through send(name, args), which never rejects. A refusal comes back as {ok: false, error}, and so does no
 * reply, with the key NO_REPLY of ui/src/send.js: show it with notice(error), from ui/src/notice.js. noticeDone(text)
 * there says a success, such as a rename, with a text from t(key).
 * Each text is one table of texts.toml, with en and pt, such as ["deck.next"]. t(key, params) gives it in the language
 * of the browser, with each {name} taken from params.
 *
 * Only the connection to /api/events writes the mirror. It comes back after 1, 2 and 4 s, then every 8 s, and at once
 * when the page comes back into view: the old one may have died with no word. The event disconnected reloads the page,
 * and so does a caps with another role than the page shows: the page comes back with the role it has now. Each caps
 * also brings the run, a random text the app picks each time it opens. A run other than the one before reloads the page
 * too, so it never goes on with the code of an app that closed.
 */

/** @import { Commands, State } from "./contract.js" */
/** @typedef {"pc" | "phone" | "public" | "remote"} Role */
/**
 * @typedef {{frame: number, seconds: number, aired: number, out_seconds: number, track: number, mic: number,
 *   out: number, readers: number}} Meter
 */

const RETRY_MS = [1000, 2000, 4000, 8000];
const OFFLINE_AFTER_MS = 2500;

/** @type {Role | null} */
let role = null;
/** @type {readonly (keyof Commands)[]} */
let caps = Object.freeze([]);
/** @type {State} */
let state = Object.freeze({});
let rev = -1;
let run = "";
let online = true;
/** @type {Readonly<Meter> | null} */
let meter = null;
let tries = 0;
let retryTimer = 0;
let offlineTimer = 0;
/** @type {EventSource | null} */
let source = null;
/** @type {Set<() => void>} */
const listeners = new Set();
/** @type {Set<() => void>} */
const hearers = new Set();

export const mirror = Object.freeze({
  get role() { return role; },
  get caps() { return caps; },
  get state() { return state; },
  get rev() { return rev; },
  get online() { return online; },
  get meter() { return meter; },
  /** @param {() => void} fn */
  subscribe(fn) { listeners.add(fn); },
  /** @param {() => void} fn */
  hear(fn) { hearers.add(fn); },
});

/**
 * Runs each fn. One that throws does not stop the ones after it: its error goes on as an uncaught error of the page.
 * @param {Set<() => void>} fns
 */
function runEach(fns) {
  for (const fn of fns) {
    try {
      fn();
    } catch (error) {
      reportError(error);
    }
  }
}

function tell() {
  runEach(listeners);
}

function count() {
  if (!document.hidden) {
    offlineTimer = setTimeout(() => {
      online = false;
      tell();
    }, OFFLINE_AFTER_MS);
  }
}

function reached() {
  tries = 0;
  clearTimeout(offlineTimer);
  online = true;
  tell();
}

function lost() {
  source?.close();
  retryTimer = setTimeout(connect, RETRY_MS[Math.min(tries, RETRY_MS.length - 1)]);
  if (!tries) count();
  tries += 1;
}

function connect() {
  clearTimeout(retryTimer);
  source?.close();
  source = new EventSource("/api/events");
  source.addEventListener("open", reached);
  source.addEventListener("error", lost);
  source.addEventListener("caps", (event) => {
    const given = JSON.parse(event.data, (_, value) => Object.freeze(value));
    if (run && given.run !== run) location.reload();
    ({ role, commands: caps, run } = given);
    tell();
  });
  source.addEventListener("state", (event) => {
    const given = JSON.parse(event.data, (_, value) => Object.freeze(value));
    const seen = Object.entries(given.state).filter(([, slice]) => Object.keys(slice).length);
    ({ rev } = given);
    state = Object.freeze(Object.fromEntries(seen));
    tell();
  });
  source.addEventListener("meter", (event) => {
    meter = JSON.parse(event.data, (_, value) => Object.freeze(value));
    runEach(hearers);
  });
  source.addEventListener("disconnected", () => location.reload());
}

document.addEventListener("visibilitychange", () => {
  clearTimeout(offlineTimer);
  if (document.hidden) return;
  connect();
  if (tries) count();
});

connect();
