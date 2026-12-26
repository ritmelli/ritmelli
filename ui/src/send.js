import { command } from "./transports/local.js";

/** @import { Commands, Message } from "./contract.js" */

/**
 * @typedef {{ok: true, rev: number, data: unknown} | {ok: false, rev: number, error: Message}} Reply
 */

export const NO_REPLY = "send.no_reply";

/**
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export function send(name, args) {
  return command(name, args);
}
