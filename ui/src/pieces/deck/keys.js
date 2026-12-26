import { notice } from "../../notice.js";
import { browserKeeps, pageKeyActs } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it, each when `pageKeyActs` lets a key of the page act. Esc also stops a deck left
 * empty by a stream that failed (`queue.play_failed`) or by Next with an empty queue (`stopped_empty`), since autoplay
 * can be waiting to play the next track, and leaves any other error on the screen. Space keeps the page from
 * scrolling, also held or while the search is open, but not with a Ctrl, Alt or Windows key held, nor while
 * `browserKeeps` leaves it to the browser. For a role that may not send toggle neither key acts, so a Space meant for
 * something else never pauses the music of everyone. The page still keeps that Space, so it does not press the button
 * that has the focus either.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  document.addEventListener("keydown", (event) => {
    const space = event.code === "Space";
    const held = event.ctrlKey || event.metaKey || event.altKey;
    if (space && !held && !browserKeeps(event.target)) event.preventDefault();
    if (!mirror.caps.includes("toggle") || !pageKeyActs(event)) return;
    const { playback: deck, queue } = mirror.state;
    const waits = deck?.error?.key === "queue.play_failed" || queue?.stopped_empty;
    if (space) toggle();
    else if (event.key === "Escape" && (deck?.track || waits)) {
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
