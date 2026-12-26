import { seen } from "./seen.js";

const TAP_MS = 500;
const TAP_PX = 24;
/** @type {PointerEvent | null} */
let pointer = null;
/** @type {EventTarget[]} */
let pressed = [];
/** @type {{path: EventTarget[], x: number, y: number, time: number, touch: boolean} | null} */
let before = null;

/** Whether what the click before pressed left the page. A key drawn again is not gone while its place shows. */
function gone() {
  const still = before?.path.find((each) => each instanceof Element && each.isConnected);
  return still instanceof Element && !seen(still);
}

/**
 * Stops the second press of a double click when the first one took away what it pressed, such as a result that closes
 * the search, the veil or a key of a dialog, or a line of a menu: it would act on what lay under it. The browser counts
 * the presses of a mouse, by the time and the distance set in the system. A touchstart has no count, and the browser
 * also counts a tap that was stopped, so a tap is the second only within TAP_MS and TAP_PX. A click with no count comes
 * from the keyboard and always acts. The pointercancel lets go of what took the press at its pointerdown.
 * @param {MouseEvent | TouchEvent} event
 */
function check(event) {
  if (event.type === "click" && !event.detail) return;
  const { clientX: x, clientY: y } = "changedTouches" in event ? event.changedTouches[0] : event;
  const second = before?.touch
    ? event.timeStamp - before.time <= TAP_MS && Math.hypot(x - before.x, y - before.y) <= TAP_PX
    : event.detail > 1;
  if (second && gone()) {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (pointer) event.target?.dispatchEvent(new PointerEvent("pointercancel", pointer));
  } else if (event.type === "touchstart") removeEventListener("touchstart", check, true);
  // A press on a row that is drawn again before the release gives no click, and the next one there still has count 2.
  else if (event.type === "mousedown") before = null;
  else {
    before = { path: pressed, x, y, time: event.timeStamp, touch: pointer?.pointerType === "touch" };
    // Only after a tap that closed something: until a touchstart that can be stopped is over, no scroll starts.
    if (before.touch) setTimeout(() => gone() && addEventListener("touchstart", check, { capture: true, passive: false }));
  }
}

// The path of the pointerdown, since the click of a captured pointer, as on the waveform, lands on what captured it.
addEventListener("pointerdown", (event) => {
  pointer = event;
  const path = event.composedPath();
  const key = event.target instanceof Element ? event.target.closest("button") : null;
  pressed = key ? path.slice(path.indexOf(key)) : path;
}, true);
addEventListener("mousedown", check, true);
addEventListener("click", check, true);
