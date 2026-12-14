import { notice } from "../../notice.js";
import { browserKeeps, covered } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it. Neither acts while something covers the page; the browser keeps both while a
 * dialog or a popover other than the notice is open or the key went to a text field. Space never scrolls the page.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || browserKeeps(event.target)) return;
    if (event.code === "Space") {
      event.preventDefault();
      if (!event.repeat && !covered()) toggle();
    } else if (event.key === "Escape" && !event.repeat && mirror.state.playback?.track && !covered()) {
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
