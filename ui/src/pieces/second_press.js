import { NOTICE } from "./overlay.js";
import { seen } from "./seen.js";

const RUN_MS = 500;
const NEAR_PX = 4;
const NEAR_FINGER_PX = 20;

/** @type {PointerEvent | null} */
let last = null;
/** Whether a dialog opened or closed in the run of quick presses on one spot that the last press goes on. */
let stray = false;
/** Whether the last press does nothing. */
let lost = false;
/** How many times a dialog opened or closed: by now, by the last press, and by when the last key went down. */
let turns = 0;
let atPress = 0;
let atKey = 0;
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
 * place shows. A finger and a pen, which Windows gives as touch, act unless their press is lost: their count comes only
 * after they have moved a slider. The click does what its mousedown found, since the page can change and a finger can
 * land in between.
 * @param {MouseEvent & {pointerType?: string, sourceCapabilities?: {firesTouchEvents: boolean} | null}} event
 */
function check(event) {
  // The click of a key or of a screen reader has no pointer.
  if (lost && (event.type === "mousedown" || event.pointerType)) return stop(event);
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
  if (stopped) stop(event);
}

/** @param {Event} event */
function stop(event) {
  event.preventDefault();
  event.stopImmediatePropagation();
}

/**
 * Whether a press comes in time and on the spot to go on the run of the last one.
 * @param {PointerEvent} event
 */
function goesOn({ timeStamp, clientX, clientY, pointerType }) {
  if (!last || timeStamp - last.timeStamp >= RUN_MS) return false;
  return Math.hypot(clientX - last.clientX, clientY - last.clientY) <= (pointerType === "mouse" ? NEAR_PX : NEAR_FINGER_PX);
}

/**
 * An open dialog leaves the notice inert, so a press on it would go through to a key of the dialog that it hides.
 * @param {PointerEvent} event
 */
function onNotice({ clientX: x, clientY: y }) {
  const box = document.querySelector(NOTICE)?.getBoundingClientRect();
  const inside = box && box.left < x && x < box.right && box.top < y && y < box.bottom;
  return Boolean(inside && document.querySelector("dialog[open]"));
}

new MutationObserver((changes) => {
  if (changes.some(({ target }) => target instanceof HTMLDialogElement)) turns += 1;
}).observe(document, { subtree: true, attributeFilter: ["open"] });
/**
 * A press is lost when it goes on a run of quick presses on one spot, of any pointer, in which a dialog opened or
 * closed: the person aimed it at what the spot showed before. The browser counts no presses of a finger in time, so the
 * run goes by the time and the distance here.
 */
addEventListener("pointerdown", (event) => {
  stray = goesOn(event) && (stray || atPress !== turns);
  lost = stray || onNotice(event);
  [last, atPress] = [event, turns];
  if (lost) return event.stopImmediatePropagation();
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
// The repeats of a held key act on what had the focus as it went down, not on what a dialog that opens or closes gives it.
addEventListener("keydown", (event) => {
  if (!event.repeat) atKey = turns;
  else if (atKey !== turns) stop(event);
}, true);
