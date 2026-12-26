import { notice } from "../notice.js";

/** @import { State } from "../contract.js" */
/** @import { Tools } from "../main.js" */
/** @import { Reply } from "../send.js" */

/** Shuffle and Repeat, each with where the state says it is on. */
const TURNED = {
  shuffle: (/** @type {State} */ state) => Boolean(state.queue?.shuffle),
  repeat: (/** @type {State} */ state) => Boolean(state.playback?.repeat),
};

/**
 * Whether the deck plays or loads, so a play or pause button pauses it.
 * @param {State["playback"]} playback
 */
export function busy(playback) {
  return playback?.status === "playing" || playback?.status === "loading";
}

/**
 * What a play or pause button sends: a pause while a quick sound plays, which silences it and leaves a stopped deck
 * stopped, else a toggle. A toggle of a deck that plays or loads pauses it as a pause does. A role that may not send
 * toggle sends the pause or the resume that the button shows, so two people who press it at once ask for the same.
 * @param {Tools["mirror"]} mirror
 */
export function playKey({ caps, state: { playback } }) {
  if (playback?.on_top?.length) return "pause";
  if (caps.includes("toggle")) return "toggle";
  return busy(playback) ? "pause" : "resume";
}

/**
 * A key of Shuffle or Repeat, in the dock as in the queue: a press sends its command with the other of what the state
 * says, through `told`, which shows a refusal as the piece of the key does. Returns the draw of the key, which shows it
 * pressed while it is on.
 * @param {HTMLElement} key
 * @param {keyof typeof TURNED} name
 * @param {Pick<Tools, "send" | "mirror">} tools
 * @param {(sent: Promise<Reply>) => unknown} told
 */
export function turnKey(key, name, { send, mirror }, told) {
  const on = () => TURNED[name](mirror.state);
  key.addEventListener("click", () => told(send(name, { on: !on() })));
  return () => key.setAttribute("aria-pressed", String(on()));
}

const STATE_WAIT_MS = 5000;
const LOOK_MS = 50;

/**
 * Waits for the reply of a command that answers once its track starts, and shows its refusal. When something newer took
 * the deck before that, it says nothing, unless the deck gave up and is left with no track: then it shows the error of
 * the deck, which a scrolled page leaves out of view. The reply and the state come on two connections, in any order, so
 * it waits for the state the reply is about before it decides. A state that takes longer than STATE_WAIT_MS shows
 * nothing: an old notice much later is worse than none.
 * @param {Promise<Reply>} sent
 * @param {Tools["mirror"]} mirror
 */
export async function toldStart(sent, mirror) {
  const reply = await sent;
  if (reply.ok) return;
  if (reply.error.key !== "kernel.superseded") return notice(reply.error);
  const limit = Date.now() + STATE_WAIT_MS;
  while (mirror.rev < reply.rev && Date.now() < limit) await new Promise((done) => setTimeout(done, LOOK_MS));
  const { track, error } = mirror.state.playback ?? {};
  if (!track && error && Date.now() < limit) notice(error);
}
