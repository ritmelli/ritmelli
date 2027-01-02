/** @import { Reply } from "./send.js" */

/** The key of a command with no reply. This module imports no transport, so a transport may import it. */
export const NO_REPLY = "send.no_reply";
/** The key of a command whose press began in a session that is over. It has no text, as no notice shows it. */
export const SESSION_OVER = "session_over";

/** @returns {Reply} */
export function noReply(key = NO_REPLY) {
  return { ok: false, rev: -1, error: { key, params: {}, text: key } };
}
