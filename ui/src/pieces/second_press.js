import { seen } from "./seen.js";

/** @type {PointerEvent | null} */
let pointer = null;
let touched = false;
/** @type {EventTarget[]} */
let pressed = [];
/** @type {EventTarget[]} */
let clicked = [];
/** @type {EventTarget[]} */
let before = [];

/**
 * Stops the second press of a double click when the first one took away what it pressed, such as a result that closes
 * the search, the veil or a key of a dialog, or a line of a menu: it would act on what lay under it. The browser counts
 * the presses of a mouse or a pen, by the time and the distance set in the system. A key drawn again has not left while
 * its place shows. A click with no count comes from the keyboard and always acts, and so does a touch, whose count
 * comes only after it has moved a slider. The pointercancel lets go of what took the press at its pointerdown.
 * @param {MouseEvent & {sourceCapabilities?: {firesTouchEvents: boolean} | null}} event
 */
function check(event) {
  if (event.sourceCapabilities?.firesTouchEvents ?? touched) return;
  if (event.type === "click" && !event.detail) return;
  const still = before.find((each) => each instanceof Element && each.isConnected);
  if (event.detail > 1 && still instanceof Element && !seen(still)) {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (pointer) event.target?.dispatchEvent(new PointerEvent("pointercancel", pointer));
    clicked = before;
  } else if (event.type === "click") clicked = pressed;
  else before = [];
}

addEventListener("pointerdown", (event) => {
  // A press with no click, as on a disabled button or on a row drawn again before the release, leaves nothing.
  [before, clicked] = [clicked, []];
  touched = event.pointerType === "touch";
  if (touched) return;
  pointer = event;
  // The path of the press, since the click of a captured pointer, as on the waveform, lands on what captured it.
  const path = event.composedPath();
  const key = event.target instanceof Element ? event.target.closest("button") : null;
  pressed = key ? path.slice(path.indexOf(key)) : path;
}, true);
addEventListener("mousedown", check, true);
addEventListener("click", check, true);
