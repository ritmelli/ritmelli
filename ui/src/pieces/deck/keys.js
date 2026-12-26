import { notice } from "../../notice.js";
import { browserKeeps, pageKeyActs } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it, each when `pageKeyActs` lets a key of the page act. Esc also stops a deck left
 * empty by a stream that failed (`queue.play_failed`), since autoplay can be waiting to try the next track, and leaves
 * any other error on the screen. From a Tab until the next press of the mouse or of a finger, Space presses the button
 * that has the focus instead. `:focus-visible` cannot tell that button from one a click left with the focus, since any
 * key turns it on there too. Space keeps the page from scrolling, also held or while the search is open, but not with a
 * Ctrl, Alt or Windows key held, nor while `browserKeeps` leaves it to the browser. For a role that may not send toggle
 * neither key acts, so a Space meant for something else never pauses the music of everyone. The page still keeps that
 * Space, so it does not press a button that a click left with the focus either.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  let tabbed = false;
  let kept = false;
  document.addEventListener("pointerdown", () => {
    tabbed = false;
  }, true);
  document.addEventListener("keydown", (event) => {
    const space = event.code === "Space";
    const held = event.ctrlKey || event.metaKey || event.altKey;
    if (event.key === "Tab" && !held) tabbed = true;
    const presses = space && !held && tabbed && event.target instanceof HTMLButtonElement;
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
