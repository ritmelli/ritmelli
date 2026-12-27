const MOST_PRESSES = 10;

/**
 * Holds each click in `root` to the button its press began on: a click on another one does nothing. The browser clicks
 * what lies under a finger as it lifts, so a list that changed in between gives the click to another item, and a finger
 * that slips can click the button beside. `item` is the attribute that names an item of the list, so a button drawn
 * again for the same item takes the click, and beside the buttons of an item only the item counts. A finger that lands
 * beside the items can still click the nearest button, so that press counts by what now lies at its point. During a view
 * transition the root of the page takes each press, whatever lies there, and its click acts.
 * Each pointer has its own press, which counts for one click: the label of a control sends a second one, which acts.
 * WebKit gives the click of a finger as one of the mouse, so a click whose pointer has no press counts as the click of
 * the last press. A press goes at the next one after its click. Only the main button of a mouse clicks, so no other one
 * leaves a press. The click of a tap can come after the next tap, on a busy page, so the press of a drag, which has no
 * click, is told from it only as MOST_PRESSES come after it, as many as two hands give at once.
 * @param {HTMLElement} root
 * @param {string} item
 */
export function clickPressedOnly(root, item) {
  /** @param {EventTarget | null} target */
  const named = (target) => {
    const at = target instanceof Element ? target : null;
    return { of: at?.closest(`[${item}]`)?.getAttribute(item), button: at?.closest("button")?.classList[0] };
  };
  /** @typedef {{event: PointerEvent, on: ReturnType<typeof named>, clicked: boolean}} Press */
  /** @type {Map<number, Press>} */
  const presses = new Map();
  /** @type {Press | undefined} */
  let last;
  document.addEventListener("pointerdown", (event) => {
    if (event.button > 0) return;
    for (const [id, { clicked }] of presses) if (clicked || id === event.pointerId) presses.delete(id);
    for (const id of [...presses.keys()].slice(0, 1 - MOST_PRESSES)) presses.delete(id);
    last = { event, on: named(event.target), clicked: false };
    presses.set(event.pointerId, last);
  }, true);
  document.addEventListener("pointercancel", (event) => presses.delete(event.pointerId), true);
  document.addEventListener("click", (event) => {
    const press = presses.get(event.pointerId) ?? last;
    if (!press || press.clicked || !event.detail) return;
    press.clicked = true;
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
