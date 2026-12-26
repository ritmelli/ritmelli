import { notice } from "../../notice.js";
import { browserKeeps, pageKeyActs } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it, each when `pageKeyActs` lets a key of the page act. Esc also stops a deck left
 * empty by a stream that failed (`queue.play_failed`), since autoplay can be waiting to try the next track, and leaves
 * any other error on the screen. Space keeps the page from scrolling, also held or while the search is open, but not
 * with a Ctrl, Alt or Windows key held, nor while the browser keeps it: a dialog or a popover other than the notice is
 * open, or the key went to a text field.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  document.addEventListener("keydown", (event) => {
    const space = event.code === "Space";
    const held = event.ctrlKey || event.metaKey || event.altKey;
    if (space && !held && !browserKeeps(event.target)) event.preventDefault();
    if (!pageKeyActs(event)) return;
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
    if (event.code === "Space" && !browserKeeps(event.target)) event.preventDefault();
  });
}
