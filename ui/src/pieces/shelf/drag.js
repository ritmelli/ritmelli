/**
 * Drag a record from the shelf onto a deck on the two-deck desk, as in v0.7.0 (themes/ritmelli/shelf.js): with the
 * mouse, moving past DRAG_PX lifts the cover; with touch, holding HOLD_MS lifts it with a short vibration, locking
 * shelf scrolling while lifted, cancelling on a quick swipe past TOUCH_PX, suppressing the browser's long-press menu,
 * and opening the record menu when released without moving. Dropping on the deck on air plays it now; dropping on the
 * next deck cues it next unless it is already next; dropping elsewhere or pressing Esc returns the cover to the shelf.
 */

import { onEscape } from "../overlay.js";

/** @import { LibraryRecord } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const DRAG_PX = 6;
const TOUCH_PX = 8;
const HOLD_MS = 450;
const VIBRATE_MS = 12;
const CONTEXT_MS = 800;
const RETURN_MS = 200;
const TWO_DECKS = "(min-width: 1400px) and (min-aspect-ratio: 20/19)";
const REDUCED = "(prefers-reduced-motion: reduce)";

/**
 * @typedef {{id: number, touch: boolean, origin: Element, li: HTMLLIElement, cover: HTMLElement,
 *   record: LibraryRecord, x0: number, y0: number, x: number, y: number, xl: number, yl: number,
 *   dx: number, dy: number, phase: "waiting" | "lifted" | "dragging", timer: number,
 *   target: HTMLElement | null, flying: HTMLDivElement | null}} Drag
 */

/**
 * @param {HTMLElement} root
 * @param {HTMLElement} records
 * @param {{record: (id: string) => LibraryRecord | undefined, play: (each: LibraryRecord) => void,
 *   playNext: (each: LibraryRecord) => void, openMenu: (id: string) => void,
 *   mirror: Tools["mirror"], t: Tools["t"]}} actions
 * @returns {() => void}
 */
export function dragToDeck(root, records, { record: find, play, playNext, openMenu, mirror, t }) {
  if (!root.closest(".desk")) return () => {};
  const twoDecks = matchMedia(TWO_DECKS);
  const reduced = matchMedia(REDUCED);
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
   * @param {number} x
   * @param {number} y
   * @returns {{deck: HTMLElement, action: "now" | "next"} | null}
   */
  function targetAt(x, y) {
    const deck = document.elementFromPoint(x, y)?.closest(".desk #deck, .desk #next_deck");
    return deck instanceof HTMLElement ? { deck, action: deck.id === "next_deck" ? "next" : "now" } : null;
  }

  /**
   * @param {HTMLDivElement} flying
   * @param {Drag} active
   */
  function position(flying, active) {
    flying.style.transform = `translate(${active.x - active.dx}px, ${active.y - active.dy}px)`;
  }

  /**
   * @param {Drag} active
   * @param {{deck: HTMLElement, action: "now" | "next"} | null} found
   */
  function highlight(active, found) {
    const next = found?.deck ?? null;
    if (active.target && active.target !== next) delete active.target.dataset.dropTarget;
    if (found) found.deck.dataset.dropTarget = t(found.action === "now" ? "shelf.play_now" : "shelf.play_next");
    active.target = next;
  }

  function finish() {
    if (!drag) return;
    clearTimeout(drag.timer);
    if (drag.touch) drag.origin.removeEventListener("touchmove", lockTouch);
    if (drag.target) delete drag.target.dataset.dropTarget;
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

  /** @param {Drag} active */
  function lift(active) {
    clearTimeout(active.timer);
    if (drag !== active) return;
    if (!twoDecks.matches || !active.li.isConnected) return finish();
    const box = active.cover.getBoundingClientRect();
    active.phase = "lifted";
    active.xl = active.x;
    active.yl = active.y;
    active.dx = active.x0 - box.left;
    active.dy = active.y0 - box.top;
    const flying = Object.assign(document.createElement("div"), { className: "flying-record" });
    flying.setAttribute("aria-hidden", "true");
    Object.assign(flying.style, { width: `${box.width}px`, height: `${box.height}px` });
    flying.append(active.cover.cloneNode(true));
    document.body.append(flying);
    active.flying = flying;
    position(flying, active);
    active.li.classList.add("lifted");
    document.body.classList.add("dragging-record");
    getSelection()?.removeAllRanges();
    try { records.setPointerCapture(active.id); } catch { /* pointer left */ }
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
    if (!box || !twoDecks.matches || reduced.matches) return flying.remove();
    flying.classList.add("returning");
    flying.style.transform = `translate(${box.left}px, ${box.top}px)`;
    setTimeout(() => flying.remove(), RETURN_MS);
  }

  /** @param {LibraryRecord} record */
  function sameNext(record) {
    const next = mirror.state.queue?.items[0];
    if (!next) return false;
    return next.ref === `shelf:${record.id}`
      || Boolean(record.youtube_id && (next.ref === `youtube:${record.youtube_id}` || next.video === record.youtube_id));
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
    if (drag || !twoDecks.matches || event.button !== 0 || !event.isPrimary) return;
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
      xl: event.clientX, yl: event.clientY, dx: 0, dy: 0, phase: "waiting",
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
      if (Math.hypot(drag.x - drag.xl, drag.y - drag.yl) < TOUCH_PX) return;
      drag.phase = "dragging";
    }
    if (!twoDecks.matches) return drag.flying ? returnBack(drag, drag.flying) : finish();
    if (!drag.flying) return;
    position(drag.flying, drag);
    highlight(drag, targetAt(drag.x, drag.y));
  });

  addEventListener("pointerup", (event) => {
    if (swallow === event.pointerId) { swallow = null; suppress(); return; }
    if (!drag || event.pointerId !== drag.id) return;
    if (drag.phase === "waiting") return finish();
    suppress();
    const { record, phase, flying } = drag;
    if (phase === "lifted") {
      finish();
      setTimeout(() => { if (twoDecks.matches) openMenu(record.id); }, 0);
      return;
    }
    const found = twoDecks.matches ? targetAt(event.clientX, event.clientY) : null;
    if (!found) return flying ? returnBack(drag, flying) : finish();
    finish();
    const current = find(record.id);
    if (!current) return;
    if (found.action === "now") play(current);
    else if (!sameNext(current)) playNext(current);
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
    if (!twoDecks.matches || !(event.target instanceof Element) || !event.target.closest(".play")) return;
    if (drag?.touch || Date.now() - touchedAt < CONTEXT_MS) {
      event.preventDefault();
      event.stopImmediatePropagation();
      return;
    }
    if (event.button !== 2) return;
    const id = event.target.closest(".cover, .key")?.closest("li[data-id]")?.getAttribute("data-id");
    if (!id) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (!drag) openMenu(id);
  }, true);

  records.addEventListener("dragstart", (event) => {
    if (twoDecks.matches && event.target instanceof Element && event.target.closest(".play")) event.preventDefault();
  });

  /** @param {Event} event */
  function lockTouch(event) {
    if (drag?.touch && drag.phase !== "waiting" && event.cancelable) event.preventDefault();
  }

  function syncTouchLock() {
    if (twoDecks.matches) records.addEventListener("touchmove", lockTouch, { passive: false });
    else records.removeEventListener("touchmove", lockTouch);
  }
  syncTouchLock();
  twoDecks.addEventListener("change", () => {
    syncTouchLock();
    if (!twoDecks.matches) finish();
  });
  return sync;
}
