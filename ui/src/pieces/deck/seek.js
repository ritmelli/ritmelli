import { notice } from "../../notice.js";
import { seen } from "../seen.js";
import { clock, deckStatus, position } from "./air.js";

/** @import { Tools } from "../../main.js" */

const SETTLE_MS = 350;
const THUMB_PX = 16;
const FINGER_PX = 24;
const KEY_STEPS_S = new Map([["ArrowRight", 5], ["ArrowUp", 5], ["ArrowLeft", -5], ["ArrowDown", -5], ["PageUp", 30], ["PageDown", -30]]);
const END_KEY_S = 3;
const KEY_ROOM_S = 0.5;

/**
 * The bar of the time of the deck and the clock of its elapsed time. The bar follows the second of the deck. A drag
 * moves the clock at once and seeks on release, a key moves it and seeks at once, and both hold the bar until the
 * track, its deckStatus, its starting flag or its anchor changes, or SETTLE_MS after the change event that ends them.
 * A drag also ends SETTLE_MS after its pointer lifts or the bar loses its capture, as when the bar loses its box under
 * a mouse: Chrome gives no change to a thumb that is back on the second it had before the drag or at the last change.
 * It ends at once when the browser cancels the pointer, as of a finger that scrolls the page. A change after the hold
 * ended, or on a bar out of sight, seeks nothing: Chrome gives one to a bar that turns off or hides during a drag, and
 * to a finger that scrolled. A touch takes the thumb only within FINGER_PX of its middle, and the input of a touch
 * elsewhere ends a hold and puts the bar and the clock back on the second of the deck. Call tick from the draw of the
 * caller, once the bar has its max.
 * @param {HTMLInputElement} bar
 * @param {HTMLElement} elapsed
 * @param {Tools} tools
 */
export function seekBar(bar, elapsed, { send, mirror, t }) {
  const held = () => {
    const deck = mirror.state.playback;
    return JSON.stringify([deck?.track?.ref, deckStatus(mirror), deck?.starting, deck?.anchor]);
  };
  let known = held();
  let settle = 0;
  let grabbed = true;
  let dragging = false;

  function share() {
    return Number(bar.max) ? bar.valueAsNumber / Number(bar.max) : 0;
  }

  function fill() {
    bar.style.setProperty("--f", share().toFixed(4));
    const spoken = t("deck.time_of", { elapsed: clock(bar.valueAsNumber), length: clock(Number(bar.max)) });
    if (bar.getAttribute("aria-valuetext") !== spoken) bar.setAttribute("aria-valuetext", spoken);
  }

  function holding() {
    const key = held();
    if (key !== known) [known, dragging] = [key, false];
    return dragging;
  }

  function release() {
    clearTimeout(settle);
    settle = setTimeout(() => {
      dragging = false;
    }, SETTLE_MS);
  }

  function tick() {
    if (holding()) return;
    const seconds = position(mirror);
    const text = clock(seconds);
    if (elapsed.textContent !== text) elapsed.textContent = text;
    if (bar.valueAsNumber !== seconds) bar.value = String(seconds);
    fill();
  }

  /** @param {number} x */
  function near(x) {
    const box = bar.getBoundingClientRect();
    const thumb = parseFloat(getComputedStyle(bar).getPropertyValue("--thumb-width")) || THUMB_PX;
    return Math.abs(x - box.left - thumb / 2 - share() * (box.width - thumb)) <= FINGER_PX;
  }

  bar.addEventListener("pointerdown", (event) => {
    grabbed = event.pointerType !== "touch" || near(event.clientX);
  });
  for (const type of ["pointerup", "lostpointercapture"]) bar.addEventListener(type, release);
  bar.addEventListener("pointercancel", () => {
    dragging = false;
  });
  bar.addEventListener("keydown", (event) => {
    grabbed = true;
    const step = KEY_STEPS_S.get(event.key);
    const length = Number(bar.max);
    const seconds = event.key === "End" ? length - END_KEY_S : step === undefined ? null : bar.valueAsNumber + step;
    if (seconds === null || event.altKey || event.ctrlKey || event.metaKey) return;
    event.preventDefault();
    bar.value = String(Math.min(seconds, length - KEY_ROOM_S));
    for (const type of ["input", "change"]) bar.dispatchEvent(new Event(type));
  });
  bar.addEventListener("input", () => {
    clearTimeout(settle);
    dragging = grabbed;
    if (grabbed) {
      elapsed.textContent = clock(bar.valueAsNumber);
      fill();
    } else tick();
  });
  bar.addEventListener("change", () => {
    if (!holding()) return;
    if (seen(bar)) send("seek", { seconds: bar.valueAsNumber }).then((reply) => {
      if (!reply.ok) notice(reply.error);
    });
    release();
  });
  return { tick };
}
