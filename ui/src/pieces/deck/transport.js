import { told } from "../../notice.js";
import { busy, playKey, toldStart, turnKey } from "../play.js";
import { pressUnderFinger } from "../press.js";

/** @import { Tools } from "../../main.js" */
/** @typedef {{title: string, run: () => void}} Start */

const ACTIONS = {
  idle: "deck.play", loading: "deck.pause", playing: "deck.pause", paused: "deck.resume", ended: "deck.play_again",
};

/**
 * The transport buttons in `root`: previous, play or pause and next, and repeat when `root` has it. Each sends its
 * command and shows a refusal in the notice, next by `toldStart`. Each in `.buttons` goes down under a finger. `draw`
 * writes from the state what play or pause does, which buttons are off and which are pressed, and when it turns off the
 * button that has the focus, as Next when the queue empties, it gives the focus to play or pause, or to repeat where
 * `root` has it while play is off too. `toggle` sends what play or pause sends, by `playKey`, and nothing while play or
 * pause is off, as a click on it does. With nothing on the deck nor in the history and no quick sound, play takes the
 * title and the run that `start` gives, and is off while it gives nothing. For a role that may not send toggle,
 * previous always goes back one track, and never starts the one on the deck over.
 * @param {HTMLElement} root
 * @param {Tools} tools
 * @param {() => Start | null} [start]
 */
export function transport(root, { send, mirror, t }, start = () => null) {
  /** @param {string} name */
  const button = (name) => /** @type {HTMLButtonElement | null} */ (root.querySelector(`.${name}`));
  const [toggler, previous, next] = /** @type {HTMLButtonElement[]} */ (["toggle", "previous", "next"].map(button));
  const repeat = button("repeat");
  const drawRepeat = repeat && turnKey(repeat, "repeat", { send, mirror }, told);
  const begun = () => {
    const { playback, queue } = mirror.state;
    return playback?.track || queue?.history?.length || playback?.on_top?.length ? null : start();
  };

  function toggle() {
    if (toggler.disabled) return;
    const begin = begun();
    if (begin) begin.run();
    else told(send(playKey(mirror), {}));
  }

  function draw() {
    const deck = mirror.state.playback;
    const status = deck?.status ?? "idle";
    const quick = Boolean(deck?.on_top?.length);
    const [held, begin] = [document.activeElement, begun()];
    root.toggleAttribute("data-pausing", quick || busy(deck));
    const action = t(quick ? "deck.pause" : ACTIONS[status]);
    toggler.title = begin?.title ?? (root.closest(".desk") ? t("deck.with_space", { action }) : action);
    next.disabled = !mirror.state.queue?.items.length;
    const empty = !deck?.track && !mirror.state.queue?.history?.length;
    previous.disabled = empty;
    toggler.disabled = empty && !quick && !begin;
    drawRepeat?.();
    if (held instanceof HTMLButtonElement && held.disabled && root.contains(held)) (toggler.disabled ? repeat : toggler)?.focus();
  }

  for (const [name, each] of Object.entries({ previous, next, repeat })) {
    if (each) each.title = t(`deck.${name}`);
  }
  previous.addEventListener("click", () => {
    told(send("previous", mirror.caps.includes("toggle") ? {} : { track: true }));
  });
  next.addEventListener("click", () => toldStart(send("skip", {}), mirror));
  toggler.addEventListener("click", toggle);
  pressUnderFinger(/** @type {HTMLElement} */ (root.querySelector(".buttons")), "button");
  return { draw, toggle };
}
