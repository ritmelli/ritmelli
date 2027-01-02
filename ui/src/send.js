import { mirror } from "./mirror.js";
import { NO_REPLY, noReply, SESSION_OVER } from "./no_reply.js";
import { ofEnded, ofNow } from "./presses.js";
import { command } from "./transport.js";

/** @import { Commands, Message } from "./contract.js" */

/**
 * @typedef {{ok: true, rev: number, data: unknown} | {ok: false, rev: number, error: Message}} Reply
 */

/**
 * What ends each command that waits for its reply, with the mirror.returns at which it went.
 * @type {Map<() => void, number>}
 */
const waiting = new Map();

/**
 * Sends a command, and never rejects. While `mirror.online` is false, it sends nothing and says no reply at
 * once: the network would hold the command, and run it when it comes back. The same goes for a page back in view that
 * still shows the state of before, and for a press that began on that state, by `presses.js`: a press on Pause could be
 * on a song that is paused by now. A press that began in a session that is over is refused with SESSION_OVER, and no
 * notice shows that. So is a command that still waits as its session ends, at once: each piece hears of its command
 * only from here, so no late reply shows in the next session, and none holds a key until it comes. The public role has
 * no card and shows no state that a press could be on, so a code typed there always goes.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function send(name, args) {
  const now = mirror.role === "public" || (mirror.online && mirror.current && ofNow());
  if (!now) return noReply(ofEnded() ? SESSION_OVER : NO_REPLY);
  return new Promise((done) => {
    const end = () => done(noReply(SESSION_OVER));
    waiting.set(end, mirror.returns);
    command(name, args).then(done).finally(() => waiting.delete(end));
  });
}

mirror.subscribe(() => {
  for (const [end, its] of waiting) if (its < mirror.ended) end();
});
