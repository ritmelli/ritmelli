import { notice } from "../../notice.js";
import { browserKeeps, pageKeyActs } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

/** The keys after which the button that a Tab reached still takes Space, as Space itself. */
const STAYS = ["Enter", "Shift", "Control", "Alt"];

/**
 * The keys of the track on the deck, on the whole page, for the piece that shows that track: Space plays or pauses it
 * through `toggle`, and Esc stops it, each when `pageKeyActs` lets a key of the page act. Esc also stops a deck left
 * empty by a stream that failed (`queue.play_failed`) or by Next with an empty queue (`stopped_empty`), since autoplay
 * can be waiting to play the next track. A stop clears any error, and with nothing to stop Esc leaves the error on the
 * screen. Space presses instead the button that a Tab gave the focus, as long as the person has done nothing since but
 * press Space or a key of STAYS, and no Enter pressed since is still down. `:focus-visible` cannot tell that button
 * from one that a click left with the focus, since any key turns it on. The first keydown of a Space says whose it is:
 * of `presser`, the button that a Tab reached, or of `taker`, the element that `browserKeeps` left to the browser. Both
 * let go of it once that element loses the focus, an Enter goes to a button, or the mouse or a finger presses anywhere,
 * and `presser` also at the wheel or at another key out of STAYS. `browserKeeps` is asked again for `taker` at each
 * repeat and at the release, so they do not press the button of the queue once Esc has closed it. A Space of neither,
 * such as one that plays or pauses, presses no button, also as it is let go. Space keeps the page from scrolling, also
 * held or while the search is open, but not with a Ctrl, Alt or Windows key held, nor while `browserKeeps` leaves it to
 * the browser. For a role that may not send toggle neither key acts on the deck, so a Space meant for something else
 * never pauses the music of everyone. The page still keeps that Space, so it does not press a button that a click left
 * with the focus either.
 * @param {Tools} tools
 * @param {() => void} toggle
 */
export function pageKeys({ send, mirror }, toggle) {
  let tabbing = false;
  /** @type {EventTarget | null} */
  let tabbed = null;
  /** @type {EventTarget | null} */
  let presser = null;
  /** @type {EventTarget | null} */
  let taker = null;
  let entering = false;
  const forget = () => {
    tabbing = entering = false;
    tabbed = presser = null;
  };
  const release = () => {
    presser = taker = null;
  };
  addEventListener("pointerdown", forget, true);
  addEventListener("wheel", forget, { capture: true, passive: true });
  // On the window, since the Esc that closes the search or a pane of the phone stops at the document.
  addEventListener("keydown", (event) => {
    if (event.key === "Enter") {
      entering = true;
      if (event.target instanceof HTMLButtonElement) release();
    }
    if (event.code === "Space" || STAYS.includes(event.key)) return;
    forget();
    tabbing = event.key === "Tab";
  }, true);
  addEventListener("pointerdown", release, true);
  document.addEventListener("focusout", release);
  document.addEventListener("focusin", (event) => {
    tabbed = tabbing && event.target instanceof HTMLButtonElement ? event.target : null;
    tabbing = false;
  });
  /** @param {EventTarget | null} target */
  const takes = (target) => target === presser || (target === taker && browserKeeps(target));
  document.addEventListener("keydown", (event) => {
    const space = event.code === "Space";
    const held = event.ctrlKey || event.metaKey || event.altKey;
    const presses = space && !held && !entering && event.target === tabbed;
    if (space && !event.repeat) {
      presser = presses ? event.target : null;
      taker = browserKeeps(event.target) ? event.target : null;
    }
    if (space && !held && !takes(event.target)) event.preventDefault();
    if (presses || !mirror.caps.includes("toggle") || !pageKeyActs(event)) return;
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
    if (event.key === "Tab") tabbing = false;
    if (event.key === "Enter") entering = false;
    if (event.code === "Space" && !takes(event.target)) event.preventDefault();
  });
}
