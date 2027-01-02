/** @import { Reply } from "./send.js" */

/** The key of a command with no reply. This module imports no transport, so a transport may import it. */
export const NO_REPLY = "send.no_reply";

/** @returns {Reply} */
export function noReply() {
  return { ok: false, rev: -1, error: { key: NO_REPLY, params: {}, text: NO_REPLY } };
}
