import { noReply, SESSION_OVER } from "../no_reply.js";
import { frozen } from "./local.js";

/** @import { Commands, State } from "../contract.js" */
/** @import { Page } from "../mirror.js" */
/** @import { Reply } from "../send.js" */

/**
 * The transport of a page served from another place: the page link. A pass opens one WebSocket, which carries the
 * commands and what the mirror shows. The docstring of src/ritmelli/transports/mock_link.py tells each message.
 */

const GREETING_MS = 10000;
const SILENCE_MS = 45000;
const REPLY_MS = 40000;
const LINGER_MS = 2000;
const METER_MS = 250;
/** How far past its end a track may be and still be on its first lap. */
const LAPPED_S = 2;
const NO_LEVEL = { out_seconds: 0, track: 0, mic: 0, out: 0, readers: 0 };

const mark = /** @type {HTMLMetaElement} */ (document.querySelector("meta[name=ritmelli-link]"));
const link = new URL(mark.content, document.baseURI);
/** @type {readonly (keyof Commands)[]} */
let commands = Object.freeze([]);
/** @type {(name: string, args: object) => Promise<Reply>} */
let ask;
let sent = 0;

/**
 * Sends a command. It never rejects: no reply comes back as a refusal, with the key NO_REPLY, at once with no
 * connection or when it closes, and else after REPLY_MS. One that still waits as its session ends is refused at once
 * with SESSION_OVER, also on a page out of view: its reply would show in the next session, and hold a key until then.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function command(name, args) {
  return ask(name, args);
}

/** Always true: the link counts its silence itself, as its meter runs on with no word from the other end. */
export async function answers() {
  return true;
}

/**
 * Opens the connection that writes the mirror, and returns what closes it. The page takes the remote role at once, with
 * the commands of the connection before, so it draws with no link and keeps its controls while it connects again. The
 * connection is lost when it closes, when its first message takes GREETING_MS, and after SILENCE_MS with no other.
 * Once closed it writes nothing more, and gives up a pass still on its way: a browser opens at most six connections to
 * one address, so six passes asked on a network that died would hold the next one back. Its socket stays for LINGER_MS,
 * and then until each command has its reply: a page just out of view still sends the last volume of a drag, and hears
 * of the song it asked for.
 * @param {Page} page
 */
export function open(page) {
  let closed = false, silence = 0, pulse = 0, counted = -1;
  /** @type {WebSocket | null} */
  let socket = null;
  /** @type {Map<string, (reply: Reply) => void>} */
  const waiting = new Map();
  const gone = new AbortController();

  function leave() {
    if (waiting.size) setTimeout(leave, LINGER_MS);
    else socket?.close();
  }

  /**
   * @param {string} id
   * @param {Reply} reply
   */
  function answer(id, reply) {
    waiting.get(id)?.(reply);
    waiting.delete(id);
  }

  function lost() {
    socket?.close();
    for (const id of waiting.keys()) answer(id, noReply());
    if (!closed) page.lost();
  }

  /** @param {number} ms */
  function listen(ms) {
    clearTimeout(silence);
    silence = setTimeout(lost, ms);
  }

  /**
   * Meters the track, as the link brings no meter: `age` is the seconds it played since its anchor, or null when the
   * other end does not know. A track that waits for a slow stream stands still. One past its end is on another lap of
   * Repeat, which moves no anchor, so its second is not known. A pause reaches the state before its anchor does, and
   * until then the last meter holds the second.
   * @param {{state: State, age: number | null}} given
   */
  function meter({ state: { playback }, age }) {
    clearInterval(pulse);
    const { track, status, anchor } = playback ?? {};
    const plays = status === "playing", waits = status === "loading" && anchor?.frame;
    if (anchor && age !== null && (plays || waits)) {
      const { frame } = anchor, start = performance.now() / 1000 - anchor.seconds - age;
      const last = (track?.duration ?? Infinity) + LAPPED_S;
      const tick = () => {
        const seconds = performance.now() / 1000 - start, lapped = seconds > last;
        if (lapped) clearInterval(pulse);
        page.meter(lapped ? null : Object.freeze({ ...NO_LEVEL, frame: frame + 1, aired: frame, seconds }));
      };
      counted = frame;
      if (plays) pulse = setInterval(tick, METER_MS);
      tick();
    } else if (status !== "paused" || anchor?.frame !== counted) page.meter(null);
  }

  /** @param {MessageEvent<string>} event */
  function take(event) {
    const given = frozen(event);
    if (given.type === "reply") answer(given.id, given);
    if (given.is === "no_session") for (const id of waiting.keys()) answer(id, noReply(SESSION_OVER));
    if (closed) return;
    listen(SILENCE_MS);
    if (given.type === "caps") {
      ({ commands } = given);
      page.caps({ role: "remote", commands });
    } else if (given.type === "status") {
      if (given.is !== "on") meter({ state: {}, age: null });
      page.status(given.is);
    } else if (given.type === "state") {
      page.state(given);
      if (!closed) meter(given);
    }
  }

  async function connect() {
    try {
      const response = await fetch(new URL("pass", link), { method: "POST", signal: gone.signal });
      const given = response.status === 401 ? null : await response.json();
      if (!given) return page.refused();
      const live = new URL("live", link);
      live.protocol = live.protocol.replace("http", "ws");
      const wire = new WebSocket(live);
      wire.addEventListener("open", () => wire.send(JSON.stringify({ type: "hello", protocol: 1, pass: given.pass })));
      wire.addEventListener("message", take);
      wire.addEventListener("close", lost);
      socket = wire;
    } catch {
      lost();
    }
  }

  ask = (name, args) => new Promise((done) => {
    if (socket?.readyState !== WebSocket.OPEN) return done(noReply());
    sent += 1;
    const id = String(sent);
    waiting.set(id, done);
    setTimeout(answer, REPLY_MS, id, noReply());
    socket.send(JSON.stringify({ type: "command", id, name, args }));
  });
  page.caps({ role: "remote", commands });
  listen(GREETING_MS);
  connect();
  return () => {
    closed = true;
    gone.abort();
    clearTimeout(silence);
    clearInterval(pulse);
    setTimeout(leave, LINGER_MS);
  };
}
