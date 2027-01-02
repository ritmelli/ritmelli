import { answers, open } from "./transport.js";

/**
 * The mirror: the copy of the state on the page, that every piece reads.
 *
 * A piece is ui/src/pieces/<piece>/piece.js, with its piece.css, and its texts.toml when it shows text. It exports
 * mount(root, {send, mirror, t}), and its layout in ui/src/layouts/ calls it in its place. The ambient, behind every
 * layout, mounts itself when ui/src/main.js imports it, before the first state can come.
 * - mirror.role: "pc", "phone", "public" or "remote", from the caps event that opens each connection; null before the
 *   first. A page with a page link is "remote" from the start.
 * - mirror.caps: the commands this role may send. Show no control whose command is not in it, and read it in each draw,
 *   not in mount.
 * - mirror.state: the slices this role sees. A slice is missing before the first state and when this role sees no field
 *   of it, and so is a field this role does not see: check before you read. tsc asks for the check of a field only when
 *   the phone does not see it.
 * - mirror.rev: the revision of that state; -1 before the first one.
 * - mirror.online: false once the app has been out of reach for 2.5 s with the page in view.
 * - mirror.outage: why the page is not live, null while it is. "link" says that online is false. Only the page link
 *   brings the others: "host_away", the computer that plays the music does not answer; "no_session"; and "not_known",
 *   the link no longer knows who opened the page. The last two also empty the state. On a page with no state, the
 *   first two last until one comes: the card gives the focus back as it closes, and the page under it shows by then.
 * - mirror.subscribe(fn): fn runs after each change of any of these. It does not run as the view changes the next two,
 *   so read them at the moment of the act, as send does.
 * - mirror.current: false on a page back in view until its first new state, as the one it shows is of before. It stays
 *   true on the page of the pc, which keeps its connection out of view, and on a page with no state yet.
 * - mirror.returns: how many times that first new state came or a session ended, so what began at another count is of
 *   before.
 * - mirror.ended: the count of returns as the last session ended, so what began below it is of a session that is over.
 * - mirror.away: true while a page that has a state is out of view: it lets its connection go, so nothing tells it what
 *   is on the deck. It stays false on the page of the pc, and on a page with no state yet.
 * - mirror.meter: the last meter of the sound, or null before the first one and with no sound. It is not
 *   state: frame is the frame of the sound it was read at, and seconds the second of the deck at that frame. aired is
 *   the frame its track came on air at, the frame of the anchor of a start or a handover: past the frame of the anchor
 *   in the state, the meter reads a track the state does not show yet. out_seconds is the second the outgoing track
 *   was at in the last handover. With the page link it only counts from the anchor, with no level, and is null while it
 *   cannot tell the second.
 * - mirror.hear(fn): fn runs after each new meter, and subscribe does not.
 *
 * When a layout moves, measures or listens to parts of a piece, mount returns them in an object, as in
 * const { text, outgoingCover } = hero(places.hero, tools). The layout never looks for a part by a class or an id that
 * the piece writes in its markup. partOf finds a part and throws when the markup lacks it: a part that mount does not
 * use itself needs it. What a layout asks about a click is a function the piece exports, such as playsRow of the queue.
 *
 * Draw once in mount, then again in fn. Read the mirror and never write it: each field is frozen, so a write throws,
 * a nested one too, and tsc refuses an assignment or a push before the page runs.
 * Send only through send(name, args), which never rejects. A refusal comes back as {ok: false, error}, and so does no
 * reply, with the key NO_REPLY of no_reply.js: show it with notice(error), from ui/src/notice.js. noticeDone(text)
 * there says a success, such as a rename, with a text from t(key).
 * send counts a command for the press that acts now. One sent from a timer or after a reply goes in ofPress(fn) of
 * ui/src/presses.js, to count for the press that asked for it, and one that no press asks for goes in alone(fn).
 * Each text is one table of texts.toml, with en and pt, such as ["deck.next"]. t(key, params) gives it in the language
 * of the browser, with each {name} taken from params.
 *
 * Only the open transport writes the mirror. It comes back after 1, 2 and 4 s, then every 8 s, and at once
 * when the page comes back into view: the old one may have died with no word. The event disconnected reloads the page,
 * and so does a caps with another role than the page shows: the page comes back with the role it has now. Each caps
 * also brings the run, a random text the app picks each time it opens. A run other than the one before reloads the page
 * too, so it never goes on with the code of an app that closed. The page link brings no run and reloads no page, and a
 * page that is "not_known" opens no connection again.
 *
 * A PC that sleeps and a network that dies close no connection, and the browser can say nothing for minutes. So a page
 * in view that hears nothing for SILENT_MS asks the app for a small answer. With the answer, all is well, as with a
 * paused PC with no sound, and the count starts again. With none, the connection is lost, as one that fails. The page
 * link counts its silence itself.
 *
 * Out of view, a page that has a state lets its connection go. A browser opens at most six connections to one address,
 * so six tabs of a phone that kept theirs would leave none for a command or for the files of the next tab. The page of
 * the pc keeps its own, so its window shows the state of now as soon as it is back.
 */

/** @import { Commands, State } from "./contract.js" */
/** @typedef {"pc" | "phone" | "public" | "remote"} Role */
/** @typedef {"link" | "host_away" | "no_session" | "not_known"} Outage */
/**
 * @typedef {{frame: number, seconds: number, aired: number, out_seconds: number, track: number, mic: number,
 *   out: number, readers: number}} Meter
 */

const RETRY_MS = [1000, 2000, 4000, 8000];
const OFFLINE_AFTER_MS = 2500;
const SILENT_MS = 6000;

/** @type {Role | null} */
let role = null;
/** @type {readonly (keyof Commands)[]} */
let caps = Object.freeze([]);
/** @type {State} */
let state = Object.freeze({});
let rev = -1;
let run = "";
let online = true;
/** @type {Outage | null} */
let outage = null;
let current = true;
let returns = 0;
let ended = 0;
/** @type {Readonly<Meter> | null} */
let meter = null;
let tries = 0;
let retryTimer = 0;
let offlineTimer = 0;
let silentTimer = 0;
/** @type {(() => void) | null} */
let closeTransport = null;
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
  get outage() { return online || outage === "not_known" ? outage : "link"; },
  get current() { return current; },
  get returns() { return returns; },
  get ended() { return ended; },
  get away() { return document.hidden && !keeps(); },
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

/** Counts the silence from now, with the page in view. */
function listen() {
  clearTimeout(silentTimer);
  silentTimer = document.hidden ? 0 : setTimeout(ask, SILENT_MS);
}

/** What it asked no longer matters once the page hears something, loses the connection or goes out of view. */
async function ask() {
  const silence = silentTimer;
  const answered = await answers();
  if (silence !== silentTimer) return;
  if (answered) listen();
  else lost();
}

function reached() {
  listen();
  tries = 0;
  clearTimeout(offlineTimer);
  online = true;
  tell();
}

function lost() {
  clearTimeout(silentTimer);
  silentTimer = 0;
  closeTransport?.();
  retryTimer = setTimeout(connect, RETRY_MS[Math.min(tries, RETRY_MS.length - 1)]);
  if (!tries) count();
  tries += 1;
}

/** Empties the state as a session ends. A press that began in it sends nothing to the next one, nor does its timer. */
function ends() {
  [state, rev, meter] = [Object.freeze({}), -1, null];
  returns += 1;
  ended = returns;
}

function refused() {
  clearTimeout(silentTimer);
  silentTimer = 0;
  letGo();
  outage = "not_known";
  ends();
  tell();
}

/** Whether the page keeps its connection out of view. */
function keeps() {
  return role === "pc" || rev < 0;
}

function letGo() {
  clearTimeout(retryTimer);
  closeTransport?.();
}

/**
 * What the open transport calls, with each given frozen.
 * @typedef {typeof page} Page
 */
const page = {
  reached,
  lost,
  refused,
  /**
   * As a session ends, the card of "host_away" closes before the one of "no_session" opens. So it gives the focus back
   * to a row of the queue while the row is there, and the queue passes it on.
   * @param {"on" | "host_away" | "no_session"} is
   */
  status(is) {
    if (is === "no_session") {
      page.status("on");
      ends();
    }
    if (is !== "on") outage = is;
    else if (rev >= 0) outage = null;
    reached();
  },
  /** A session ended on a connection of before. What began before the state of now, or with none yet, is of it. */
  over() {
    if (mirror.away || !current) returns += 1;
    ended = returns;
    tell();
  },
  /** @param {{role: Role, commands: readonly (keyof Commands)[], run?: string}} given */
  caps(given) {
    if (run && given.run !== run) location.reload();
    ({ role, commands: caps, run = "" } = given);
    tell();
  },
  /** @param {{rev: number, state: State}} given */
  state(given) {
    listen();
    const seen = Object.entries(given.state).filter(([, slice]) => Object.keys(slice).length);
    ({ rev } = given);
    state = Object.freeze(Object.fromEntries(seen));
    if (!current) returns += 1;
    current = true;
    outage = null;
    tell();
    if (mirror.away) letGo();
  },
  /** @param {Readonly<Meter> | null} given */
  meter(given) {
    listen();
    meter = given;
    runEach(hearers);
  },
};

function connect() {
  letGo();
  closeTransport = open(page);
  listen();
}

document.addEventListener("visibilitychange", () => {
  clearTimeout(offlineTimer);
  if (outage === "not_known") return;
  listen();
  if (mirror.away) letGo();
  if (document.hidden) return;
  current = keeps();
  connect();
  if (tries) count();
});

connect();
