import { UNANSWERED } from "../no_reply.js";

/** @import { Commands } from "../contract.js" */
/** @import { Page } from "../mirror.js" */
/** @import { Reply } from "../send.js" */

/**
 * The transport of a page served from another place: the page link. A pass, which opens one WebSocket, and then that
 * socket carries the commands and what the mirror shows. The link of --mock tells each message.
 */

const REPLY_MS = 40000;
const SILENCE_MS = 45000;
const METER_MS = 250;
/** How far past its end a track may be and still be on its first lap. */
const LAPPED_S = 2;

const mark = /** @type {HTMLMetaElement} */ (document.querySelector("meta[name=ritmelli-link]"));
const link = new URL(mark.content, document.baseURI);
/** @type {readonly (keyof Commands)[]} */
let commands = Object.freeze([]);
/** @type {((name: string, args: object) => Promise<Reply>) | null} */
let ask = null;
let sent = 0;

/**
 * Sends a command. It never rejects: no reply comes back as UNANSWERED, at once when the socket is closed or closes.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function command(name, args) {
  return ask?.(name, args) ?? UNANSWERED;
}

/**
 * Opens the connection that writes the mirror, and returns what closes it. The page takes the remote role at once, with
 * the commands of the connection before, so it draws with no link and keeps its controls while it connects again. The
 * page also opens a new one each time it comes back into view: the socket of the one before stays until the commands
 * sent on it have their reply, since the other end drops what a closed socket asked.
 * @param {Page} page
 */
export function open(page) {
  let closed = false, silence = 0, pulse = 0, counted = -1;
  /** @type {WebSocket | null} */
  let socket = null;
  /** @type {Map<string, (reply: Reply) => void>} */
  const waiting = new Map();

  function leave() {
    if (closed && !waiting.size) socket?.close();
  }

  function close() {
    closed = true;
    clearTimeout(silence);
    clearInterval(pulse);
    leave();
  }

  /**
   * @param {string} id
   * @param {Reply} reply
   */
  function answer(id, reply) {
    waiting.get(id)?.(reply);
    waiting.delete(id);
    leave();
  }

  function lost() {
    for (const id of waiting.keys()) answer(id, UNANSWERED);
    if (!closed) page.lost();
  }

  function heard() {
    clearTimeout(silence);
    silence = setTimeout(lost, SILENCE_MS);
  }

  function unmeter() {
    clearInterval(pulse);
    page.meter(null);
  }

  /**
   * Meters a track from its anchor, `age` seconds old: the link brings no meter. A track past its end is on another lap
   * of Repeat, which moves no anchor, so its second is not known.
   * @param {{duration: number | null}} track
   * @param {{frame: number, seconds: number}} anchor
   * @param {number} age
   */
  function meter(track, { frame, seconds }, age) {
    const start = performance.now() / 1000 - age - seconds;
    const last = (track.duration ?? Infinity) + LAPPED_S;
    const tick = () => {
      const now = performance.now() / 1000 - start;
      const heard = { frame: frame + 1, seconds: now, aired: frame, out_seconds: 0 };
      if (now > last) unmeter();
      else page.meter(Object.freeze({ ...heard, track: 0, mic: 0, out: 0, readers: 0 }));
    };
    counted = frame;
    pulse = setInterval(tick, METER_MS);
    tick();
  }

  /** @param {MessageEvent<string>} event */
  function take(event) {
    const given = JSON.parse(event.data, (_, value) => Object.freeze(value));
    if (given.type === "reply") answer(given.id, given);
    if (closed) return;
    heard();
    if (given.type === "caps") {
      ({ commands } = given);
      page.caps({ role: "remote", commands });
    } else if (given.type === "status") {
      if (given.is !== "on") unmeter();
      page.status(given.is);
    } else if (given.type === "state") {
      const { track, status, anchor } = given.state.playback;
      // A pause reaches the state before its anchor does. Until then the last meter holds the second.
      const held = status === "paused" && anchor?.frame === counted;
      page.state(given);
      clearInterval(pulse);
      if (status === "playing" && anchor && given.age !== null) meter(track, anchor, given.age);
      else if (!held) unmeter();
    }
  }

  async function connect() {
    try {
      const response = await fetch(new URL("pass", link), { method: "POST" });
      const pass = response.status === 401 ? null : (await response.json()).pass;
      if (closed) return;
      if (pass === null) {
        page.refused();
        return;
      }
      const live = new URL("live", link);
      live.protocol = live.protocol.replace("http", "ws");
      const wire = new WebSocket(live);
      wire.addEventListener("open", () => wire.send(JSON.stringify({ type: "hello", protocol: 1, pass })));
      wire.addEventListener("message", take);
      wire.addEventListener("close", lost);
      socket = wire;
      ask = (name, args) => new Promise((done) => {
        if (wire.readyState !== WebSocket.OPEN) {
          done(UNANSWERED);
          return;
        }
        sent += 1;
        const id = String(sent), late = setTimeout(answer, REPLY_MS, id, UNANSWERED);
        waiting.set(id, (reply) => {
          clearTimeout(late);
          done(reply);
        });
        wire.send(JSON.stringify({ type: "command", id, name, args }));
      });
    } catch {
      lost();
    }
  }

  page.caps({ role: "remote", commands });
  heard();
  connect();
  return close;
}
