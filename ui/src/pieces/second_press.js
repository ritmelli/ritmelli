import { seen } from "./seen.js";

const KEY = "a, button, input, label, select, textarea";
const TAP_MS = 500;
const TAP_PX = 24;
/** @type {PointerEvent | null} */
let pointer = null;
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
 * the presses of a mouse, by the time and the distance set in the system. A touchstart has no count, so a tap is also
 * the second within TAP_MS and TAP_PX. A click with no count comes from the keyboard and always acts. The pointercancel
 * lets go of what took the press at its pointerdown.
 * @param {MouseEvent | TouchEvent} event
 */
function check(event) {
  if (event.type === "click" && !event.detail) return;
  const { clientX: x, clientY: y } = "changedTouches" in event ? event.changedTouches[0] : event;
  const soon = before?.touch && event.timeStamp - before.time <= TAP_MS && Math.hypot(x - before.x, y - before.y) <= TAP_PX;
  if ((event.detail > 1 || soon) && gone()) {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (pointer) event.target?.dispatchEvent(new PointerEvent("pointercancel", pointer));
  } else if (event.type === "touchstart") removeEventListener("touchstart", check, true);
  else if (event.type === "mousedown") before = null;
  else {
    const path = event.composedPath();
    const key = event.target instanceof Element ? event.target.closest(KEY) : null;
    before = { path: key ? path.slice(path.indexOf(key)) : path, x, y, time: event.timeStamp, touch: pointer?.pointerType === "touch" };
    // Only after a tap that closed something: until a touchstart that can be stopped is over, no scroll starts.
    if (before.touch) setTimeout(() => gone() && addEventListener("touchstart", check, { capture: true, passive: false }));
  }
}

addEventListener("pointerdown", (event) => {
  pointer = event;
}, true);
addEventListener("mousedown", check, true);
addEventListener("click", check, true);
