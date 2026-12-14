import { notice } from "../../notice.js";
import { playKey } from "../play.js";
import { pressUnderFinger } from "../press.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const ACTIONS = {
  idle: "deck.play", loading: "deck.pause", playing: "deck.pause", paused: "deck.resume", ended: "deck.play_again",
};

/** @param {Reply} reply */
function told(reply) {
  if (!reply.ok) notice(reply.error);
}

/**
 * The transport buttons in `root`: previous, play or pause and next, and shuffle and repeat when `root` has them. Each
 * sends its command and shows a refusal in the notice, and each one in `.buttons` goes down under a finger. `draw`
 * writes from the state what play or pause does, which buttons are off and which are pressed; `toggle` sends what play
 * or pause sends, by `playKey`.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function transport(root, { send, mirror, t }) {
  /** @param {string} name */
  const button = (name) => /** @type {HTMLButtonElement | null} */ (root.querySelector(`.${name}`));
  const [toggler, previous, next] = /** @type {HTMLButtonElement[]} */ (["toggle", "previous", "next"].map(button));
  const [shuffle, repeat] = ["shuffle", "repeat"].map(button);

  function toggle() {
    send(playKey(mirror.state.playback), {}).then(told);
  }

  function draw() {
    const deck = mirror.state.playback;
    const status = deck?.status ?? "idle";
    const quick = Boolean(deck?.on_top.length);
    root.toggleAttribute("data-pausing", quick || status === "playing" || status === "loading");
    const action = t(quick ? "deck.pause" : ACTIONS[status]);
    toggler.title = root.closest(".desk") ? t("deck.with_space", { action }) : action;
    next.disabled = !mirror.state.queue?.items.length;
    const empty = !deck?.track && !mirror.state.queue?.history.length;
    previous.disabled = empty;
    toggler.disabled = empty && !quick;
    shuffle?.setAttribute("aria-pressed", String(Boolean(mirror.state.queue?.shuffle)));
    repeat?.setAttribute("aria-pressed", String(Boolean(deck?.repeat)));
  }

  for (const [name, each] of Object.entries({ previous, next, shuffle, repeat })) {
    if (each) each.title = t(`deck.${name}`);
  }
  previous.addEventListener("click", () => send("previous", {}).then(told));
  next.addEventListener("click", () => send("skip", {}).then(told));
  shuffle?.addEventListener("click", () => send("shuffle", { on: !mirror.state.queue?.shuffle }).then(told));
  repeat?.addEventListener("click", () => send("repeat", { on: !mirror.state.playback?.repeat }).then(told));
  toggler.addEventListener("click", toggle);
  pressUnderFinger(/** @type {HTMLElement} */ (root.querySelector(".buttons")), "button");
  return { draw, toggle };
}
