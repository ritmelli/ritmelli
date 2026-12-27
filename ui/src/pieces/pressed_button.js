const MOST_PRESSES = 10;

/**
 * Holds each click in `root` to the button its press began on: a click on another one does nothing. The browser clicks
 * what lies under a finger as it lifts, so a list that changed in between gives the click to another item, and a finger
 * that slips can click the button beside. `item` is the attribute that names an item of the list, so a button drawn
 * again for the same item takes the click, and beside the buttons of an item only the item counts. A finger that lands
 * beside the items can still click the nearest button, so that press counts by what now lies at its point. During a view
 * transition the root of the page takes each press, whatever lies there, and its click acts.
 * Each pointer has its own press, which goes at its click. The click of a finger names its pointer, and on a busy page it
 * can come after the next tap. The click of a mouse comes as it lifts, so it takes the press that lifted last: WebKit
 * gives the click of a finger as one of the mouse. A press with no click, as of a drag, goes as MOST_PRESSES come after
 * it, as many as two hands give at once. A click with no press acts, as the second one that the label of a control sends.
 * @param {HTMLElement} root
 * @param {string} item
 */
export function clickPressedOnly(root, item) {
  /** @param {EventTarget | null} target */
  const named = (target) => {
    const at = target instanceof Element ? target : null;
    return { of: at?.closest(`[${item}]`)?.getAttribute(item), button: at?.closest("button")?.classList[0] };
  };
  /** @typedef {{event: PointerEvent, on: ReturnType<typeof named>}} Press */
  /** @type {Map<number, Press>} */
  const presses = new Map();
  /** @type {Press | undefined} */
  let lifted;
  document.addEventListener("pointerdown", (event) => {
    for (const id of [...presses.keys()].slice(0, 1 - MOST_PRESSES)) presses.delete(id);
    presses.set(event.pointerId, { event, on: named(event.target) });
  }, true);
  document.addEventListener("pointerup", (event) => {
    lifted = presses.get(event.pointerId);
  }, true);
  document.addEventListener("pointercancel", (event) => presses.delete(event.pointerId), true);
  document.addEventListener("click", (event) => {
    const press = ["touch", "pen"].includes(event.pointerType) ? presses.get(event.pointerId) : lifted;
    if (!press || !event.detail) return;
    lifted = undefined;
    presses.delete(press.event.pointerId);
    const { target, clientX, clientY } = press.event;
    if (target === document.documentElement || !root.contains(/** @type {Node} */ (event.target))) return;
    const { of, button } = press.on;
    const clicked = named(of || button ? event.target : document.elementFromPoint(clientX, clientY));
    const beside = of && !(button && clicked.button);
    if (clicked.of === of && (clicked.button === button || beside)) return;
    // The menu key of an item opens its menu by itself, with the item it last held.
    event.preventDefault();
    event.stopPropagation();
  }, true);
}
