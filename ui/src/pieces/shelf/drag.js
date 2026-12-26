/**
 * Drag a record from the shelf onto the dock of the desk or its open queue, at any width, as v0.7.0 dragged it onto a
 * deck of its two-deck desk (themes/ritmelli/shelf.js): with the mouse, moving past DRAG_PX lifts the cover; with
 * touch, holding HOLD_MS lifts it with a short vibration, locking shelf scrolling while lifted, cancelling on a quick
 * swipe past TOUCH_PX, suppressing the browser's long-press menu, and putting the cover back when released without
 * moving. Dropping on the dock or on the queue does what Add to queue of the menu of the record does; dropping
 * elsewhere or pressing Esc returns the cover to the shelf. The queue stays open wherever a record is dropped.
 */

import { onEscape } from "../overlay.js";
import { refract } from "../refraction.js";

/** @import { LibraryRecord } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const DRAG_PX = 6;
const TOUCH_PX = 8;
const HOLD_MS = 450;
const VIBRATE_MS = 12;
const CONTEXT_MS = 800;
const RETURN_MS = 200;
const REDUCED = "(prefers-reduced-motion: reduce)";
const TAKES_RECORDS = "[data-takes-records]";

/**
 * @typedef {{id: number, touch: boolean, origin: Element, li: HTMLLIElement, cover: HTMLElement,
 *   record: LibraryRecord, x0: number, y0: number, x: number, y: number,
 *   dx: number, dy: number, phase: "waiting" | "lifted" | "dragging", timer: number,
 *   target: HTMLElement | null, flying: HTMLDivElement | null}} Drag
 */

/**
 * @param {HTMLElement} root
 * @param {HTMLElement} records
 * @param {{record: (id: string) => LibraryRecord | undefined, enqueue: (each: LibraryRecord) => void,
 *   t: Tools["t"]}} actions
 * @returns {() => void}
 */
export function dragToDock(root, records, { record: find, enqueue, t }) {
  if (!root.closest(".desk")) return () => {};
  const reduced = matchMedia(REDUCED);
  const label = Object.assign(document.createElement("span"), {
    className: "drop-label glass-anchored",
    textContent: t("shelf.add_to_queue"),
  });
  refract(label, "anchored");
  /** @type {Drag | null} */
  let drag = null;
  let touchedAt = 0;
  /** @type {number | null} */
  let swallow = null;
  let suppressClick = false;
  let suppressTimer = 0;

  function suppress() {
    suppressClick = true;
    clearTimeout(suppressTimer);
    suppressTimer = setTimeout(() => { suppressClick = false; }, 0);
  }

  /**
   * The piece under a point that takes a dropped record, as each one says with data-takes-records on its root.
   * @param {number} x
   * @param {number} y
   */
  function targetAt(x, y) {
    const target = document.elementFromPoint(x, y)?.closest(TAKES_RECORDS);
    return target instanceof HTMLElement ? target : null;
  }

  /**
   * @param {HTMLDivElement} flying
   * @param {Drag} active
   */
  function position(flying, active) {
    flying.style.transform = `translate(${active.x - active.dx}px, ${active.y - active.dy}px)`;
  }

  /**
   * Moves the label of the drop, centred on the flying cover, in from the sides and the top of the window, to stay
   * whole inside it: over the top of a tall queue the cover can leave no room above it.
   * @param {HTMLDivElement} flying
   */
  function shiftLabel(flying) {
    const half = label.getBoundingClientRect().width / 2;
    const box = flying.getBoundingClientRect();
    const middle = box.left + box.width / 2;
    const across = Math.max(half - middle, Math.min(0, document.documentElement.clientWidth - half - middle));
    flying.style.setProperty("--label-shift", `${across}px`);
    flying.style.setProperty("--label-lower", `${Math.max(0, -box.top - label.offsetTop)}px`);
  }

  /**
   * The dock or the queue under the pointer takes the outline, and the flying cover the label of what the drop does, as
   * the dock is lower than the cover, which would hide a label on it.
   * @param {Drag} active
   * @param {HTMLDivElement} flying
   * @param {HTMLElement | null} target
   */
  function highlight(active, flying, target) {
    if (target !== active.target) {
      if (active.target) delete active.target.dataset.dropTarget;
      if (target) {
        target.dataset.dropTarget = label.textContent;
        flying.append(label);
      } else label.remove();
      active.target = target;
    }
    if (target) shiftLabel(flying);
  }

  function finish() {
    if (!drag) return;
    clearTimeout(drag.timer);
    if (drag.touch) drag.origin.removeEventListener("touchmove", lockTouch);
    if (drag.target) delete drag.target.dataset.dropTarget;
    label.remove();
    drag.flying?.remove();
    drag.li.classList.remove("lifted");
    document.body.classList.remove("dragging-record");
    if (drag.touch) touchedAt = Date.now();
    drag = null;
  }

  function sync() {
    if (!drag) return;
    const li = records.querySelector(`li[data-id="${CSS.escape(drag.record.id)}"]`);
    const cover = li?.querySelector(".cover");
    if (!(li instanceof HTMLLIElement) || !(cover instanceof HTMLElement)) {
      swallow = drag.id;
      finish();
      return;
    }
    drag.li = li;
    drag.cover = cover;
    if (drag.phase !== "waiting") li.classList.add("lifted");
  }

  /**
   * With the mouse, the browser shuts an open queue when a press and its release both land outside it, so the queue
   * captures the pointer of the drag and the release lands on it.
   * @param {Drag} active
   */
  function lift(active) {
    clearTimeout(active.timer);
    if (drag !== active) return;
    if (!active.li.isConnected) return finish();
    const box = active.cover.getBoundingClientRect();
    active.phase = "lifted";
    active.dx = active.x0 - box.left;
    active.dy = active.y0 - box.top;
    const flying = Object.assign(document.createElement("div"), { className: "flying-record", popover: "manual" });
    flying.setAttribute("aria-hidden", "true");
    Object.assign(flying.style, { width: `${box.width}px`, height: `${box.height}px` });
    flying.append(active.cover.cloneNode(true));
    document.body.append(flying);
    flying.showPopover();
    active.flying = flying;
    position(flying, active);
    active.li.classList.add("lifted");
    document.body.classList.add("dragging-record");
    getSelection()?.removeAllRanges();
    const holder = document.querySelector(`${TAKES_RECORDS}:popover-open`) ?? records;
    try { holder.setPointerCapture(active.id); } catch { /* pointer left */ }
    if (active.touch) navigator.vibrate?.(VIBRATE_MS);
  }

  /**
   * @param {Drag} active
   * @param {HTMLDivElement} flying
   */
  function returnBack(active, flying) {
    const { record } = active;
    active.flying = null;
    finish();
    const box = records.querySelector(`li[data-id="${CSS.escape(record.id)}"] .cover`)?.getBoundingClientRect();
    if (!box || reduced.matches) return flying.remove();
    flying.classList.add("returning");
    flying.style.transform = `translate(${box.left}px, ${box.top}px)`;
    setTimeout(() => flying.remove(), RETURN_MS);
  }

  records.addEventListener("click", (event) => {
    if (!suppressClick) return;
    suppressClick = false;
    clearTimeout(suppressTimer);
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);

  records.addEventListener("pointerdown", (event) => {
    if (swallow === event.pointerId) swallow = null;
    if (drag || event.button !== 0 || !event.isPrimary) return;
    const origin = event.target instanceof Element ? event.target : null;
    const button = origin?.closest(".play");
    const li = button?.closest("li[data-id]");
    const cover = button?.querySelector(".cover");
    if (!origin || !(li instanceof HTMLLIElement) || !(cover instanceof HTMLElement)) return;
    const record = find(li.dataset.id ?? "");
    if (!record) return;
    /** @type {Drag} */
    const active = {
      id: event.pointerId, touch: event.pointerType !== "mouse", origin, li, cover, record,
      x0: event.clientX, y0: event.clientY, x: event.clientX, y: event.clientY,
      dx: 0, dy: 0, phase: "waiting",
      timer: 0, target: null, flying: null,
    };
    drag = active;
    if (active.touch) {
      origin.addEventListener("touchmove", lockTouch, { passive: false });
      active.timer = setTimeout(() => lift(active), HOLD_MS);
    }
  });

  addEventListener("pointermove", (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    drag.x = event.clientX;
    drag.y = event.clientY;
    if (!drag.touch && !(event.buttons & 1)) return drag.flying ? returnBack(drag, drag.flying) : finish();
    if (drag.phase === "waiting") {
      const moved = Math.hypot(drag.x - drag.x0, drag.y - drag.y0);
      if (drag.touch) {
        if (moved > TOUCH_PX) finish();
        return;
      }
      if (moved < DRAG_PX) return;
      lift(drag);
      if (!drag?.flying) return;
      drag.phase = "dragging";
    } else if (drag.phase === "lifted") {
      if (Math.hypot(drag.x - drag.x0, drag.y - drag.y0) <= TOUCH_PX) return;
      drag.phase = "dragging";
    }
    if (!drag.flying) return;
    position(drag.flying, drag);
    highlight(drag, drag.flying, targetAt(drag.x, drag.y));
  });

  addEventListener("pointerup", (event) => {
    if (swallow === event.pointerId) { swallow = null; suppress(); return; }
    if (!drag || event.pointerId !== drag.id) return;
    if (drag.phase === "waiting") return finish();
    suppress();
    const { record, phase, flying } = drag;
    if (phase === "lifted") return finish();
    if (!targetAt(event.clientX, event.clientY)) return flying ? returnBack(drag, flying) : finish();
    finish();
    const current = find(record.id);
    if (current) enqueue(current);
  });

  addEventListener("pointercancel", (event) => {
    if (swallow === event.pointerId) swallow = null;
    if (!drag || event.pointerId !== drag.id) return;
    if (drag.flying) returnBack(drag, drag.flying);
    else finish();
  });

  onEscape("flight", () => Boolean(drag?.flying), () => {
    if (!drag?.flying) return;
    swallow = drag.id;
    returnBack(drag, drag.flying);
  });

  records.addEventListener("contextmenu", (event) => {
    if (!(event.target instanceof Element) || !event.target.closest(".play")) return;
    if (drag || Date.now() - touchedAt < CONTEXT_MS) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);

  records.addEventListener("dragstart", (event) => {
    if (event.target instanceof Element && event.target.closest(".play")) event.preventDefault();
  });

  /** @param {Event} event */
  function lockTouch(event) {
    if (drag?.touch && drag.phase !== "waiting" && event.cancelable) event.preventDefault();
  }

  records.addEventListener("touchmove", lockTouch, { passive: false });
  return sync;
}
