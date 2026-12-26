import { notice } from "../../notice.js";
import { browserKeeps, covered, pageKeyActs } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

/** A piece, a dialog or a menu: what the page moves the focus inside of, as to the next Remove of the queue. */
const PLACE = "dialog, [popover], section";

/** @param {KeyboardEvent} event */
const withKeyHeld = (event) => event.ctrlKey || event.metaKey || event.altKey;

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it, each when `pageKeyActs` lets a key of the page act. Esc also stops a deck left
 * empty by a stream that failed (`queue.play_failed`), since autoplay can be waiting to try the next track, and leaves
 * any other error on the screen. Until the next press of the mouse or of a finger, Space presses instead a button that
 * a Tab stopped on, or that the page moved the focus to from one of those in the same PLACE. A button that only gets
 * the focus back, as Esc, a dialog or the search closes what it opened, counts by a Tab that stopped on it, not by one
 * in there, so `last` keeps the focus on the page apart from the one over it. `:focus-visible` cannot tell any of this,
 * since any key turns it on, also on a button that a click left with the focus. Space keeps the page from scrolling,
 * also held or while the search is open, but not with a Ctrl, Alt or Windows key held, nor while `browserKeeps` leaves
 * it to the browser. For a role that may not send toggle neither key acts on the deck, so a Space meant for something
 * else never pauses the music of everyone. The page still keeps that Space, so it does not press a button that a click
 * left with the focus either.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  /** @type {WeakSet<EventTarget>} */
  let reached = new WeakSet();
  /** @type {Map<boolean, {target: Element, place: Element | null}>} */
  const last = new Map();
  let key = "";
  let kept = false;
  document.addEventListener("pointerdown", () => {
    reached = new WeakSet();
    key = "";
  }, true);
  // On the window, since the Esc that closes the search or a pane of the phone stops at the document.
  addEventListener("keydown", (event) => {
    key = withKeyHeld(event) ? "" : event.key;
  }, true);
  document.addEventListener("focusin", (event) => {
    const target = /** @type {Element} */ (event.target);
    const place = target.closest(PLACE);
    const over = covered();
    const before = last.get(over);
    const moved = before && before.place === place && reached.has(before.target) && key !== "Escape";
    if (before && key === "Tab") reached.delete(before.target);
    if (moved || key === "Tab") reached.add(target);
    last.set(over, { target, place });
    key = "";
  });
  document.addEventListener("keydown", (event) => {
    const space = event.code === "Space";
    const held = withKeyHeld(event);
    const presses = space && !held && event.target instanceof HTMLButtonElement && reached.has(event.target);
    if (space && !event.repeat) kept = presses || browserKeeps(event.target);
    if (space && !held && !kept) event.preventDefault();
    if (presses || !mirror.caps.includes("toggle") || !pageKeyActs(event)) return;
    const deck = mirror.state.playback;
    if (space) toggle();
    else if (event.key === "Escape" && (deck?.track || deck?.error?.key === "queue.play_failed")) {
      event.preventDefault();
      send("stop", {}).then((reply) => {
        if (!reply.ok) notice(reply.error);
      });
    }
  });
  document.addEventListener("keyup", (event) => {
    if (event.code === "Space" && !kept) event.preventDefault();
  });
}
