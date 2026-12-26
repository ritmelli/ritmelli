import { notice } from "../../notice.js";
import { browserKeeps, pageKeyActs } from "../overlay.js";
import { seen } from "../seen.js";

/** @import { Tools } from "../../main.js" */

/** What gives the focus back to the page as it closes: a dialog, a menu, the queue of the desk and the search. */
const LAYER = "dialog, [popover], .overlay";

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it, each when `pageKeyActs` lets a key of the page act. Esc also stops a deck left
 * empty by a stream that failed (`queue.play_failed`), since autoplay can be waiting to try the next track, and leaves
 * any other error on the screen. Until the next press of the mouse or of a finger, Space presses instead the button
 * that a Tab stopped on. When that button leaves, hides or turns off, the one that the page gives its focus in the same
 * piece takes its place, such as the next Remove of the queue, which gets it in two steps, so each step until the next
 * key counts. Each LAYER has a stop of its own, apart from the one of the page, so a button that gets the focus back as
 * a layer closes counts by a Tab that stopped on it, not by one in there. `:focus-visible` cannot tell any of this,
 * since any key turns it on, also on a button that a click left with the focus. Space keeps the page from scrolling,
 * also held or while the search is open, but not with a Ctrl, Alt or Windows key held, nor while `browserKeeps` leaves
 * it to the browser. For a role that may not send toggle neither key acts on the deck, so a Space meant for something
 * else never pauses the music of everyone. The page still keeps that Space, so it does not press a button that a click
 * left with the focus either.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  /** @type {Map<Element | null, {target: Element, piece: Element | null}>} */
  const reached = new Map();
  let tabbing = false;
  let moving = false;
  let kept = false;
  document.addEventListener("pointerdown", () => {
    reached.clear();
    tabbing = false;
  }, true);
  document.addEventListener("focusin", (event) => {
    const target = /** @type {Element} */ (event.target);
    const layer = target.closest(LAYER);
    const piece = target.closest("section");
    const before = reached.get(layer);
    const left = before?.piece === piece ? before.target : null;
    if (left && (!seen(left) || left.matches(":disabled"))) moving = true;
    if (tabbing || (left && moving)) reached.set(layer, { target, piece });
    tabbing = false;
  });
  document.addEventListener("keydown", (event) => {
    const space = event.code === "Space";
    const held = event.ctrlKey || event.metaKey || event.altKey;
    tabbing = event.key === "Tab" && !held;
    moving = false;
    const button = event.target instanceof HTMLButtonElement ? event.target : null;
    const presses = space && !held && button !== null && reached.get(button.closest(LAYER))?.target === button;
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
