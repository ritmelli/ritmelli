import { notice } from "../../notice.js";
import { browserKeeps, pageKeyActs } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

/** The keys after which the button that a Tab reached still takes Space, as Space itself. */
const STAYS = ["Enter", "Shift", "Control", "Alt"];

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it, each when `pageKeyActs` lets a key of the page act. Esc also stops a deck left
 * empty by a stream that failed (`queue.play_failed`), since autoplay can be waiting to try the next track, and leaves
 * any other error on the screen. Space presses instead the button that a Tab gave the focus, as long as the person has
 * done nothing since but press Space or a key of STAYS. `:focus-visible` cannot tell that button from one that a click
 * left with the focus, since any key turns it on. A held Space belongs to `taker`, the element of its first keydown,
 * until that element loses the focus or the mouse or a finger presses anywhere. From then on it presses and types
 * nothing, also with the focus back on that element. Space keeps the page from scrolling, also held or while the search
 * is open, but not with a Ctrl, Alt or Windows key held, nor while `browserKeeps` leaves it to the browser. For a role
 * that may not send toggle neither key acts on the deck, so a Space meant for something else never pauses the music of
 * everyone. The page still keeps that Space, so it does not press a button that a click left with the focus either.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  let tabbing = false;
  /** @type {EventTarget | null} */
  let tabbed = null;
  /** @type {EventTarget | null} */
  let taker = null;
  const forget = () => {
    tabbing = false;
    tabbed = null;
  };
  addEventListener("pointerdown", forget, true);
  addEventListener("wheel", forget, { capture: true, passive: true });
  // On the window, since the Esc that closes the search or a pane of the phone stops at the document.
  addEventListener("keydown", (event) => {
    if (event.code === "Space" || STAYS.includes(event.key)) return;
    forget();
    tabbing = event.key === "Tab";
  }, true);
  const release = () => {
    taker = null;
  };
  addEventListener("pointerdown", release, true);
  document.addEventListener("focusout", release);
  document.addEventListener("focusin", (event) => {
    tabbed = tabbing ? event.target : null;
    tabbing = false;
  });
  document.addEventListener("keydown", (event) => {
    const space = event.code === "Space";
    const held = event.ctrlKey || event.metaKey || event.altKey;
    const presses = space && !held && event.target === tabbed && event.target instanceof HTMLButtonElement;
    if (space && !event.repeat) taker = presses || browserKeeps(event.target) ? event.target : null;
    if (space && !held && event.target !== taker) event.preventDefault();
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
    if (event.key === "Tab") tabbing = false;
    if (event.code === "Space" && event.target !== taker) event.preventDefault();
  });
}
