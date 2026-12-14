/**
 * The notice of an enqueue, for any piece that sends one: its refusal, or that the entry plays now, plays next or was
 * added.
 */

import { notice, noticeDone } from "../../notice.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

/**
 * @param {Reply} reply
 * @param {string} title
 * @param {boolean} next
 * @param {Pick<Tools, "t">} tools
 */
export function noticeQueued(reply, title, next, { t }) {
  if (!reply.ok) return notice(reply.error);
  const { playing } = /** @type {{playing: boolean}} */ (reply.data);
  noticeDone(t(playing ? "queue.playing" : next ? "queue.plays_next" : "queue.added", { title }));
}
