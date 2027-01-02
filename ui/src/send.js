import { mirror } from "./mirror.js";
import { NO_REPLY, noReply, SESSION_OVER } from "./no_reply.js";
import { ofEnded, ofNow } from "./presses.js";
import { command } from "./transport.js";

/** @import { Commands, Message } from "./contract.js" */

/**
 * @typedef {{ok: true, rev: number, data: unknown} | {ok: false, rev: number, error: Message}} Reply
 */

/**
 * Sends a command, and never rejects. While `mirror.online` is false, it sends nothing and says no reply at
 * once: the network would hold the command, and run it when it comes back. The same goes for a page back in view that
 * still shows the state of before, and for a press that began on that state, by `presses.js`: a press on Pause could be
 * on a song that is paused by now. A press that began in a session that is over is refused with SESSION_OVER, as is a
 * command whose session ends before its reply, and no notice shows that. The public role has no card and shows no state
 * that a press could be on, so a code typed there always goes.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function send(name, args) {
  const now = mirror.role === "public" || (mirror.online && mirror.current && ofNow());
  return now ? command(name, args) : noReply(ofEnded() ? SESSION_OVER : NO_REPLY);
}
