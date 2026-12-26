import { seen } from "./seen.js";

/** @type {PointerEvent | null} */
let pointer = null;
/** @type {EventTarget[]} */
let pressed = [];
/** @type {EventTarget[]} */
let before = [];

/**
 * Stops the second press of a double click when the first one took away what it pressed, such as a result that closes
 * the search, the veil or a key of a dialog, or a line of a menu: it would act on what lay under it. The browser counts
 * the presses of a mouse or a pen, by the time and the distance set in the system. A key drawn again has not left while
 * its place shows. A click with no count comes from the keyboard and always acts. The pointercancel lets go of what
 * took the press at its pointerdown.
 * @param {MouseEvent} event
 */
function check(event) {
  if (event.type === "click" && !event.detail) return;
  const still = before.find((each) => each instanceof Element && each.isConnected);
  if (event.detail > 1 && still instanceof Element && !seen(still)) {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (pointer) event.target?.dispatchEvent(new PointerEvent("pointercancel", pointer));
  // A press on a row that is drawn again before the release gives no click, and the next one there still has count 2.
  } else before = event.type === "click" ? pressed : [];
}

// The path of the pointerdown, since the click of a captured pointer, as on the waveform, lands on what captured it.
addEventListener("pointerdown", (event) => {
  pointer = event;
  const path = event.composedPath();
  const key = event.target instanceof Element ? event.target.closest("button") : null;
  pressed = key ? path.slice(path.indexOf(key)) : path;
  // A touch always acts: its count comes only after it has moved a slider.
  if (event.pointerType === "touch") before = pressed = [];
}, true);
addEventListener("mousedown", check, true);
addEventListener("click", check, true);
