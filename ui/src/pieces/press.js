const PRESS_MS = 90;
/**
 * Some of the buttons that v0.7.0 pressed under a finger, and Clear of the queue, which the phone dims as Play and Save
 * take their press; the layouts press them on the whole page.
 */
export const PRESSABLE = [
  "#search :is(button.line, .save, .queue, .options)",
  "#queue :is(.play, .save, .clear)",
  "#shelf :is(.play, .more)",
].join(", ");

/**
 * Drops each click of a mouse, a pen or a finger whose press did not begin on the same part: what is on the page can
 * come, change or leave between the two, and the click of a finger lands on what is under it by then. So does its
 * mousedown, which the browser sends as the finger lifts, and which moves a slider and takes the focus. The click of
 * the keyboard has no press, and always counts: it has an empty pointerType, or no count of clicks in a browser that
 * gives a click no pointerType, as Safari before 18.2 and Firefox before 129. On a key or a box of a part only the
 * main button counts, since the press of any other one takes the focus too and brings no click.
 * @param {(target: EventTarget | null) => readonly unknown[]} partAt What tells one part from another, first its
 *   element, if any.
 * @param {(focus: Element | null) => void} dropped Takes what had the focus before the press of what is dropped.
 */
export function countOwnPresses(partAt, dropped) {
  let press = { part: partAt(null), focus: document.activeElement };
  addEventListener("pointerdown", (event) => {
    press = { part: partAt(event.target), focus: document.activeElement };
  }, true);
  for (const type of /** @type {const} */ (["mousedown", "click"])) {
    addEventListener(type, (event) => {
      const pointer = /** @type {PointerEvent} */ (event).pointerType ?? event.detail;
      const own = partAt(event.target).every((each, n) => each === press.part[n]);
      const other = event.button > 0 && press.part[0] && /** @type {Element} */ (event.target).closest("button, input");
      if (!pointer || (own && !other)) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      dropped(press.focus);
    }, true);
  }
}

/**
 * Presses a key under a finger, as v0.7.0 did on the document: a phone gives :active late, once it knows the touch is
 * not a scroll, so a quick tap showed no press. The key under the finger that matches `keys` takes the class `down` as
 * the finger lands and keeps it PRESS_MS at least; a touch that turns into a scroll lifts it at once. With `mouse`, a
 * key goes down the same way under the mouse, as the footswitches of v0.7.0 did; only its main button presses, as the
 * others click nothing. The release counts anywhere on the page, as the mouse can leave the key before it lets go. Each
 * released key keeps its own PRESS_MS, as each footswitch of v0.7.0 did, so a second key pressed soon after does not
 * lift the first. With `acts`, a key goes down only when `acts` takes the pointer that lands on it, so a key whose
 * click acts on a part of it shows no press the click refuses.
 * @param {HTMLElement} root
 * @param {string} keys
 * @param {boolean} [mouse]
 * @param {(key: Element, event: PointerEvent) => boolean} [acts]
 */
export function pressUnderFinger(root, keys, mouse = false, acts = () => true) {
  /** @type {Element | null} */
  let key = null;
  let downAt = 0;
  /** @type {WeakMap<Element, number>} */
  const lifting = new WeakMap();
  /** @param {PointerEvent} event */
  const pressing = (event) => mouse || event.pointerType === "touch";
  /** @param {boolean} now */
  const lift = (now) => {
    const up = key;
    key = null;
    if (!up) return;
    const release = () => up.classList.remove("down");
    if (now) release();
    else lifting.set(up, setTimeout(release, PRESS_MS - (performance.now() - downAt)));
  };
  root.addEventListener("pointerdown", (event) => {
    if (!pressing(event) || event.button > 0) return;
    lift(true);
    const under = event.target instanceof Element ? event.target.closest(keys) : null;
    key = under && acts(under, event) ? under : null;
    if (!key) return;
    clearTimeout(lifting.get(key));
    key.classList.add("down");
    downAt = performance.now();
  });
  document.addEventListener("pointerup", (event) => {
    if (pressing(event)) lift(false);
  });
  document.addEventListener("pointercancel", (event) => {
    if (pressing(event)) lift(true);
  });
}
