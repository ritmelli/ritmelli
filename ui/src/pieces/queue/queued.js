/**
 * The notice of an enqueue, for any piece that sends one: its refusal, or that the entry plays now, plays next or was
 * added. While the queue sits in its record case (on the phone and on the desk under 900 px), Open opens the case,
 * scrolls to it and lights its title for a moment, as v0.7.0 did; from 900 px on the desk it has no Open, and neither
 * has it on the phone while the queue sits in a pane out of sight.
 */

import { notice, noticeDone } from "../../notice.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const LIT_MS = 1200;
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
let unlit = 0;

/** @param {HTMLElement} queue */
function opened(queue) {
  /** @type {HTMLElement | null} */ (queue.querySelector(".lid:not([hidden])[aria-expanded=false]"))?.click();
  queue.scrollIntoView({ behavior: reducedMotion.matches ? "auto" : "smooth" });
  queue.classList.add("lit");
  clearTimeout(unlit);
  unlit = setTimeout(() => queue.classList.remove("lit"), LIT_MS);
}

/**
 * @param {Reply} reply
 * @param {string} title
 * @param {boolean} next
 * @param {Pick<Tools, "t">} tools
 */
export function noticeQueued(reply, title, next, { t }) {
  if (!reply.ok) return notice(reply.error);
  const { playing } = /** @type {{playing: boolean}} */ (reply.data);
  const queue = /** @type {HTMLElement} */ (document.getElementById("queue"));
  const open = { label: t("queue.open"), run: () => opened(queue) };
  const text = t(playing ? "queue.playing" : next ? "queue.plays_next" : "queue.added", { title });
  noticeDone(text, playing || !queue.hasAttribute("data-cased") || !queue.checkVisibility() ? undefined : open);
}
