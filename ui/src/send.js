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
 * Sends a command, and never rejects. With the app out of reach it sends nothing and says no reply at once: the network
 * would hold the command, and run it when it comes back. The same goes for a page back in view that still shows the
 * state of before, where a press on Pause could be on a song that is paused by now.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function send(name, args) {
  return mirror.online && mirror.current ? command(name, args) : noReply();
}
