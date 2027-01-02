import { NOTICE } from "./overlay.js";
import { seen } from "./seen.js";

const RUN_MS = 500;
const NEAR_PX = 4;
const NEAR_FINGER_PX = 20;

/** @type {PointerEvent | null} */
let last = null;
/** Whether `turns` passed `atPress` in the run of quick presses on one spot that the last press goes on. */
let stray = false;
/** Whether the last press does nothing. */
let lost = false;
/**
 * How many times a dialog, the search of the desk or a pane of the phone opened or closed, or `moved` counted a press:
 * by now and by the last press.
 */
let turns = 0;
let atPress = 0;
/**
 * The same count by when each key went down.
 * @type {Map<string, number>}
 */
const atKey = new Map();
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
 * The dialogs that the notice lies over: the ones open as it came up, each until it opens again.
 * @type {EventTarget[]}
 */
let under = [];
/**
 * The control under a lost press, and its value as the press came.
 * @type {{control: HTMLInputElement, value: string} | null}
 */
let kept = null;

/** Counts a press on a key that can move what sits under it, as on the alert of a session, also when nothing moves. */
export function moved() {
  turns += 1;
}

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
  // The click of a key has a count of 0.
  if (lost && event.detail) return stop(event);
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
 * A finger moves a slider with no mousedown, from a touch that nothing here can cancel: under a lost press the slider
 * goes back at once and tells nothing.
 * @param {Event} event
 */
function putBack(event) {
  if (!kept || event.target !== kept.control) return;
  if (event.type === "input") kept.control.value = kept.value;
  event.stopImmediatePropagation();
}

/**
 * Whether a press lands on a notice over a dialog, which leaves it inert: the press would go through to a key that the
 * notice hides. A dialog that opened after the notice covers it, and so does each one on the phone, where it is no
 * popover.
 * @param {PointerEvent} event
 */
function onNotice({ clientX: x, clientY: y }) {
  const box = document.querySelector(NOTICE)?.getBoundingClientRect();
  const inside = box && box.left < x && x < box.right && box.top < y && y < box.bottom;
  const open = [...document.querySelectorAll("dialog[open]")];
  return Boolean(inside && open.length && open.every((each) => under.includes(each)));
}

addEventListener("beforetoggle", ({ target, newState }) => {
  if (newState !== "open" || !(target instanceof Element)) return;
  under = target.matches(NOTICE) ? [...document.querySelectorAll("dialog[open]")] : under.filter((each) => each !== target);
}, true);

new MutationObserver((changes) => {
  if (changes.some(({ target, attributeName }) => attributeName === "data-open" || target instanceof HTMLDialogElement)) turns += 1;
}).observe(document, { subtree: true, attributeFilter: ["open", "data-open"] });
// The keys of the button row stay in place as the pane changes, so a second press on one acts.
document.addEventListener("ritmelli:pane", () => {
  turns += 1;
  if (last?.target instanceof Element && seen(last.target)) atPress += 1;
});
/**
 * A press is lost when it goes on a run of quick presses on one spot, of any pointer, in which a dialog or the search
 * of the desk opened or closed, a pane of the phone took away what was pressed, or `moved` counted a press: the person
 * aimed it at what the spot showed before. The browser counts no presses of a finger in time, so the run goes by the
 * time and the distance here. Only the main button makes a run: the Back button of a mouse can be what closed the dialog.
 */
addEventListener("pointerdown", (event) => {
  if (!event.button) {
    stray = goesOn(event) && (stray || atPress !== turns);
    [last, atPress] = [event, turns];
  }
  lost = (!event.button && stray) || onNotice(event);
  kept = lost && event.target instanceof HTMLInputElement ? { control: event.target, value: event.target.value } : null;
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
for (const name of ["input", "change"]) addEventListener(name, putBack, true);
// The change of a slider comes right after the pointerup.
for (const name of ["pointerup", "pointercancel"]) addEventListener(name, () => {
  const done = kept;
  setTimeout(() => {
    if (kept === done) kept = null;
  });
}, true);
addEventListener("mousedown", check, true);
addEventListener("click", check, true);
// The repeats of a held key do nothing once `turns` went up after the key went down: the focus can be on something else
// by then. The menu of a record and the queue of the desk do not count, so a repeat can open or close them again.
addEventListener("keydown", (event) => {
  if (!event.repeat) atKey.set(event.code, turns);
  else if ((atKey.get(event.code) ?? turns) !== turns) stop(event);
}, true);
addEventListener("keyup", ({ code }) => atKey.delete(code), true);
