import { seen } from "./seen.js";

/** @type {PointerEvent | null} */
let mouse = null;
let stopped = false;
/** @type {EventTarget[]} */
let pressed = [];
/** @type {EventTarget[]} */
let clicked = [];
/** @type {EventTarget[]} */
let before = [];

/**
 * Stops the second press of a double click when the first one took away what it pressed, such as a result that closes
 * the search, the veil or a key of a dialog, or a line of a menu: it would act on what lay under it. The browser counts
 * the presses of a mouse, by the time and the distance set in the system. A key drawn again has not left while its
 * place shows. A finger and a pen, which Windows gives as touch, always act: their count comes only after they have
 * moved a slider. The click does what its mousedown found, since the page can change and a finger can land in between.
 * @param {MouseEvent & {pointerType?: string, sourceCapabilities?: {firesTouchEvents: boolean} | null}} event
 */
function check(event) {
  if (event.type === "mousedown") {
    if (event.sourceCapabilities?.firesTouchEvents) return;
    // With another button down, a press may have no pointerdown of its own: the guard forgets, and the next press acts.
    if (event.buttons !== 1) pressed = before = [];
    if (event.button) return;
    // A press with count 1 is a new run and always acts.
    if (event.detail < 2) before = [];
    const still = mouse && before.find((each) => each instanceof Element && each.isConnected);
    stopped = still instanceof Element && !seen(still);
    // It lets go of what took the press at its pointerdown.
    if (mouse && stopped) event.target?.dispatchEvent(new PointerEvent("pointercancel", mouse));
  } else if (event.pointerType !== "mouse") return;
  else clicked = stopped ? before : pressed;
  if (!stopped) return;
  event.preventDefault();
  event.stopImmediatePropagation();
}

addEventListener("pointerdown", (event) => {
  // A press with no click, as on a disabled button or on a row drawn again before the release, leaves nothing.
  before = clicked;
  clicked = pressed = [];
  mouse = event.pointerType === "mouse" && !event.button ? event : null;
  if (!mouse) return;
  stopped = false;
  // The path of the press, since the click of a captured pointer, as on the waveform, lands on what captured it.
  const path = event.composedPath();
  const key = event.target instanceof Element ? event.target.closest("button") : null;
  pressed = key ? path.slice(path.indexOf(key)) : path;
}, true);
// With another button held, a press comes as a pointermove, and on a disabled button as nothing more.
addEventListener("pointermove", (event) => {
  if (event.button === 0 && event.buttons & 1) stopped = false;
}, true);
addEventListener("mousedown", check, true);
addEventListener("click", check, true);
