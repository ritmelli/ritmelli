import { mirror } from "./mirror.js";
import { ofNow } from "./presses.js";
import { command } from "./transports/local.js";

/** @import { Commands, Message } from "./contract.js" */

/**
 * @typedef {{ok: true, rev: number, data: unknown} | {ok: false, rev: number, error: Message}} Reply
 */

export const NO_REPLY = "send.no_reply";

/** @returns {Reply} */
export function noReply() {
  return { ok: false, rev: -1, error: { key: NO_REPLY, params: {}, text: NO_REPLY } };
}

/**
 * Sends a command, and never rejects. With the card of the app out of reach up, it sends nothing and says no reply at
 * once: the network would hold the command, and run it when it comes back. The same goes for a page back in view that
 * still shows the state of before, and for a press that began on that state, by `presses.js`: a press on Pause could be
 * on a song that is paused by now. The public role has no card and shows no state that a press could be on, so a code
 * typed there always goes.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function send(name, args) {
  const now = mirror.role === "public" || (mirror.online && mirror.current && ofNow());
  return now ? command(name, args) : noReply();
}
