import { UNANSWERED } from "../no_reply.js";
import { frozen } from "./local.js";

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
 * Sends a command. It never rejects: no reply comes back as UNANSWERED, at once with no connection or when it closes.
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
 * page also opens a new one each time it comes back into view. A command asked before the socket opens goes right after
 * the hello. The connection before stays until its commands have their reply, which a closed socket never brings.
 * @param {Page} page
 */
export function open(page) {
  let closed = false, silence = 0, pulse = 0, counted = -1;
  /** @type {WebSocket | null} */
  let socket = null;
  /** @type {Map<string, {text: string, done: (reply: Reply) => void}>} */
  const waiting = new Map();

  function leave() {
    if (closed && !waiting.size) socket?.close();
  }

  function close() {
    closed = true;
    ask = null;
    clearTimeout(silence);
    clearInterval(pulse);
    leave();
  }

  /**
   * @param {string} id
   * @param {Reply} reply
   */
  function answer(id, reply) {
    waiting.get(id)?.done(reply);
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
   * Meters a track that played `age` seconds since its anchor: the link brings no meter. One that waits for a slow
   * stream stands still. One past its end is on another lap of Repeat, which moves no anchor: its second is not known.
   * @param {{duration: number | null}} track
   * @param {{frame: number, seconds: number}} anchor
   * @param {number} age
   * @param {boolean} plays
   */
  function meter(track, { frame, seconds }, age, plays) {
    const start = performance.now() / 1000 - age - seconds;
    const last = (track.duration ?? Infinity) + LAPPED_S;
    const tick = () => {
      const now = performance.now() / 1000 - start;
      if (now > last) unmeter();
      else page.meter(Object.freeze({ frame: frame + 1, aired: frame, seconds: now, out_seconds: 0, track: 0, mic: 0, out: 0, readers: 0 }));
    };
    counted = frame;
    if (plays) pulse = setInterval(tick, METER_MS);
    tick();
  }

  /** @param {MessageEvent<string>} event */
  function take(event) {
    const given = frozen(event);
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
      const plays = status === "playing", waits = status === "loading" && anchor?.frame;
      if ((plays || waits) && anchor && given.age !== null) meter(track, anchor, given.age, plays);
      else if (!held) unmeter();
    }
  }

  async function connect() {
    try {
      const response = await fetch(new URL("pass", link), { method: "POST" });
      if (response.status === 401 && !closed) page.refused();
      // A 401 has no body, so it ends in the catch, which answers who waits.
      const { pass } = await response.json();
      if (closed && !waiting.size) return;
      const live = new URL("live", link);
      live.protocol = live.protocol.replace("http", "ws");
      const wire = new WebSocket(live);
      wire.addEventListener("open", () => {
        wire.send(JSON.stringify({ type: "hello", protocol: 1, pass }));
        for (const { text } of waiting.values()) wire.send(text);
      });
      wire.addEventListener("message", take);
      wire.addEventListener("close", lost);
      socket = wire;
    } catch {
      lost();
    }
  }

  ask = (name, args) => new Promise((done) => {
    sent += 1;
    const id = String(sent), text = JSON.stringify({ type: "command", id, name, args });
    waiting.set(id, { text, done });
    setTimeout(answer, REPLY_MS, id, UNANSWERED);
    if (socket?.readyState === WebSocket.OPEN) socket.send(text);
  });
  page.caps({ role: "remote", commands });
  heard();
  connect();
  return close;
}
