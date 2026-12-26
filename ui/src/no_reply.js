/** @import { Reply } from "./send.js" */

export const NO_REPLY = "send.no_reply";

/**
 * What a transport gives for a command that got no reply.
 * @type {Reply}
 */
export const UNANSWERED = Object.freeze({
  ok: false,
  rev: -1,
  error: Object.freeze({ key: NO_REPLY, params: Object.freeze({}), text: NO_REPLY }),
});
