import { SESSION_OVER } from "./no_reply.js";
import { NOTICE } from "./pieces/overlay.js";
import { pressUnderFinger } from "./pieces/press.js";
import { refract } from "./pieces/refraction.js";
import { said } from "./texts.js";

/** @import { Message } from "./contract.js" */
/** @import { Reply } from "./send.js" */
/** @typedef {{label: string, run: () => void}} Action */

const REFUSED_MS = 6000;
const DONE_MS = 3200;
const ACTION_MS = 5000;

/**
 * With an id that is not the one of NOTICE, the box would lose its place and its size, and an open notice would hold
 * the keys of the desk, with no error: it throws here instead, and the page never gets ready.
 */
export const box = Object.assign(document.createElement("p"), {
  id: "notice",
  className: "glass-floating capsule",
  hidden: true,
});
if (!box.matches(NOTICE)) throw new Error(`The box of the notice is not ${NOTICE}`);
const lamp = Object.assign(document.createElement("span"), { className: "lamp" });
const words = document.createElement("span");
const act = Object.assign(document.createElement("button"), { type: "button" });
box.setAttribute("role", "status");
box.append(lamp, words, act);
document.body.append(box);
refract(box, "floating");
pressUnderFinger(box, "button");
let hideTimer = 0;
/** @type {Action | undefined} */
let shown;
act.addEventListener("click", () => {
  box.hidden = true;
  shown?.run();
});

/**
 * @param {string} text
 * @param {boolean} refused
 * @param {Action} [action]
 */
function show(text, refused, action) {
  lamp.hidden = !refused;
  words.textContent = text;
  shown = action;
  act.hidden = !action;
  act.textContent = action?.label ?? "";
  box.hidden = false;
  clearTimeout(hideTimer);
  hideTimer = setTimeout(() => {
    box.hidden = true;
  }, refused ? REFUSED_MS : action ? ACTION_MS : DONE_MS);
}

/**
 * Shows a refusal, but not that of a command that began in a session that is over: the person sent nothing to the
 * session of now.
 * @param {Message} error
 */
export function notice(error) {
  if (error.key !== SESSION_OVER) show(said(error), true);
}

/**
 * Waits for the reply of a command, and shows its refusal.
 * @param {Promise<Reply>} sent
 */
export async function told(sent) {
  const reply = await sent;
  if (!reply.ok) notice(reply.error);
}

/**
 * @param {string} text
 * @param {Action} [action]
 */
export function noticeDone(text, action) {
  show(text, false, action);
}
