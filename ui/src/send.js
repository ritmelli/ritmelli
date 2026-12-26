import { mirror } from "./mirror.js";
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
 * once: the network would hold the command, and run it when it comes back. The public role has no card, so a code typed
 * there always goes.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function send(name, args) {
  return mirror.online || mirror.role === "public" ? command(name, args) : noReply();
}
