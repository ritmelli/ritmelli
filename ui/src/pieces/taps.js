const MOST_TAPS = 10;

/**
 * The control that a press on `target` is for: a label, as a press on its words turns the switch in it too, or a button.
 * @param {EventTarget | null} target
 */
export function control(target) {
  const at = target instanceof Element ? target : null;
  return at?.closest("label") ?? at?.closest("button") ?? null;
}

/**
 * Stops the click of a tap that began on a different item or control of `root`, as a list can move before release. Match
 * by the item, which `attribute` names, and by action, the first class of the control, so a redraw of the same item keeps
 * its tap. A dialog draws only its items again, and two of its other keys can share that class, so each of those goes by
 * itself. WebKit reports a tap as a mouse click, so remember which pointer lifted; a mouse can click before pointerup
 * while another of its buttons is down.
 * A real mouse needs no check where each item has buttons of its own, as its click needs the same one at both ends. With
 * `mouse` its press is checked too, for buttons that stay in place and take another item.
 * @param {HTMLElement} root
 * @param {string} attribute
 * @param {boolean} [mouse]
 */
export function guardTaps(root, attribute, mouse = false) {
  /** @param {EventTarget | null} target */
  const named = (target) => {
    const [at, button] = [target instanceof Element ? target : null, control(target)];
    const item = at?.closest(`[${attribute}]`)?.getAttribute(attribute);
    return { item, button: item || !(root instanceof HTMLDialogElement) ? button?.classList[0] : button };
  };
  /** @type {Map<number, {event: PointerEvent, on: ReturnType<typeof named>}>} */
  const taps = new Map();
  /** @type {number | undefined} */
  let lifted;
  /** @param {PointerEvent} event */
  const begin = (event) => {
    if (event.pointerType === "mouse" && !mouse) return;
    taps.set(event.pointerId, { event, on: named(event.target) });
    // Clicks can lag behind later taps, and some gestures never click.
    if (taps.size > MOST_TAPS) taps.delete([...taps.keys()][0]);
  };
  document.addEventListener("pointerdown", (event) => {
    lifted = undefined;
    begin(event);
  }, true);
  // With another button of the mouse held, a press of the main one comes as a pointermove.
  if (mouse) document.addEventListener("pointermove", (event) => {
    if (event.button === 0 && event.buttons & 1) begin(event);
  }, true);
  document.addEventListener("pointerup", (event) => {
    lifted = event.pointerId;
  }, true);
  document.addEventListener("pointercancel", (event) => taps.delete(event.pointerId), true);
  document.addEventListener("click", (event) => {
    const id = event.buttons || ["touch", "pen"].includes(event.pointerType) ? event.pointerId : lifted;
    if (id === undefined || !event.detail) return;
    const tap = taps.get(id);
    if (!tap) return;
    taps.delete(id);
    const { target, clientX, clientY } = tap.event;
    if (target === document.documentElement || !root.contains(/** @type {Node} */ (event.target))) return;
    const { item, button } = tap.on;
    const clicked = named(item || button ? event.target : document.elementFromPoint(clientX, clientY));
    const beside = item && !(button && clicked.button);
    if (clicked.item === item && (clicked.button === button || beside)) return;
    event.preventDefault();
    event.stopPropagation();
  }, true);
}
