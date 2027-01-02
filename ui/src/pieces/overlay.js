import { popBack, pushBack } from "./back.js";
import "./second_press.js";
import { guardTaps } from "./taps.js";

const STEPS = /** @type {const} */ (["flight", "search", "slide", "pane"]);
/** The notice, as the sheets write it too. Its box throws as it is made when it does not match. */
export const NOTICE = "#notice";
/**
 * The notice and a record in flight are popovers on the desk only to show over what is open. The notice takes no key,
 * and the record only Esc, through its step, so no key waits for them.
 */
const COVERS = `dialog:modal, :popover-open:not(${NOTICE}, .flying-record)`;
const TYPED = [
  "textarea, select, [contenteditable=true]",
  "input:not([type=range], [type=checkbox], [type=radio], [type=button], [type=submit])",
].join(", ");
const MENU_LEFT = 12;
const MENU_RIGHT = 16;
const MENU_TOP = 60;
const MENU_BOTTOM = 108;
const MENU_GAP = 4;
/** @type {Map<string, {open: () => boolean, close: () => void}>} */
const steps = new Map();
/** @typedef {HTMLElement | null | (() => HTMLElement | null | undefined)} Opener */
/**
 * How to open each dialog that openModal has opened, open now or not, the last one opened last.
 * @type {Map<HTMLDialogElement, (opener: Opener) => void>}
 */
const modals = new Map();
let watched = 0;

/**
 * Registers what the Escape key closes before the deck stops, walked in the order of STEPS. While a dialog or a popover
 * covers the page, only a record in flight goes back. The dialog of openModal on top closes here, since the browser
 * closes at once all that opened by themselves. With none open, the key goes on to the browser, which closes an auto
 * popover such as the record menu. A dialog that takes no close request, such as the closing card and the off card, keeps
 * the key from the browser, which would close the one under it. When the key went to the search field, the field cancels
 * it to keep its text, and the browser closes nothing.
 * @param {(typeof STEPS)[number]} step
 * @param {() => boolean} open
 * @param {() => void} close
 */
export function onEscape(step, open, close) {
  steps.set(step, { open, close });
}

/**
 * Whether the keys of the page wait: something covers the page, or the key went to a text field. A pane of the phone
 * and the list of all the effects in the side panel of the desk are the page itself, so their steps hold no key: only
 * Esc takes them. A step that asks for its own key leaves itself out: what it shows does not cover it.
 * @param {EventTarget | null} [target]
 * @param {(typeof STEPS)[number] | null} [own]
 */
export function covered(target = null, own = null) {
  const open = STEPS.some((step) => !["flight", "slide", "pane"].includes(step) && step !== own && steps.get(step)?.open());
  return Boolean(document.querySelector(COVERS)) || open || typed(target);
}

/**
 * Whether a key of the page that acts once per press acts on this keydown: a new press, with no Ctrl, Alt or Windows
 * key held, while nothing covers the page and the key did not go to a text field.
 * @param {KeyboardEvent} event
 */
export function pageKeyActs(event) {
  const held = event.ctrlKey || event.metaKey || event.altKey;
  return !event.repeat && !held && !covered(event.target);
}

/**
 * Whether the browser keeps what a key does: a dialog or a popover other than the notice and a record in flight is
 * open, whose controls take the key, or the key went to a text field.
 * @param {EventTarget | null} target
 */
export function browserKeeps(target) {
  return Boolean(document.querySelector(COVERS)) || typed(target);
}

/** @param {EventTarget | null} target */
function typed(target) {
  return target instanceof Element && target.closest(TYPED) !== null;
}

/**
 * Opens a dialog over the page: a click on its veil or the back button of Android closes it, and when it closes with
 * the focus left in it or fallen to the page, the focus goes back to the control that opened it, such as the button
 * of a menu. When that control can leave the page or hide while the dialog is open, `opener` is a function that
 * finds, as the dialog closes, the control to focus: the one that opened it, or one next to it.
 * The dialog opens with no returnValue, so one that closes with no answer does not repeat the last answer.
 * The browser hides each open popover that does not hold the dialog. It closes here first, with the dialog open in it,
 * such as the one that asks before the queue is cleared, which would stay modal out of sight, and its opener takes the
 * focus.
 * A finger that lands on one control of the dialog and lifts on another clicks neither, as a mouse does by itself.
 * @param {HTMLDialogElement} dialog
 * @param {Opener} opener
 */
export function openModal(dialog, opener) {
  (modals.get(dialog) ?? watch(dialog))(opener);
}

/**
 * Opens a menu, a popover, as the approved prototype opens its record menu: its top left corner at the point of a
 * right click or a long press, or MENU_GAP under its source with no point, moved as little as it takes to keep the
 * margins of the prototype from the edges of the window, the one at the bottom above its dock. A menu taller than that
 * room keeps the margin at its bottom. A menu with no point that this move lifts over its source turns above it, or
 * opens beside it, right or left, where there is no room above. With room for none of them inside the margins, it
 * stays under its source past the margin at the bottom, or turns above it past the margin at the top, so a second
 * click on the source still lands on it while the window is tall enough for either. The source is the control the menu
 * belongs to, so the Tab key goes from that control into the menu.
 * @param {HTMLElement} box
 * @param {HTMLElement} source
 * @param {{x: number, y: number}} [point]
 */
export function openMenu(box, source, point) {
  box.showPopover({ source });
  const { width, height } = box.getBoundingClientRect();
  const control = source.getBoundingClientRect();
  const { x, y } = point ?? { x: control.left, y: control.bottom + MENU_GAP };
  let left = Math.min(innerWidth - MENU_RIGHT - width, Math.max(MENU_LEFT, x));
  let top = Math.min(innerHeight - MENU_BOTTOM - height, Math.max(MENU_TOP, y));
  if (!point && top < control.bottom && top + height > control.top) {
    const above = control.top - MENU_GAP - height;
    const right = control.right + MENU_GAP;
    const beside = control.left - MENU_GAP - width;
    if (above >= MENU_TOP) top = above;
    else if (right + width <= innerWidth - MENU_RIGHT) left = right;
    else if (beside >= MENU_LEFT) left = beside;
    else top = y + height <= innerHeight ? y : Math.max(0, above);
  }
  box.style.left = `${left}px`;
  box.style.top = `${top}px`;
}

/**
 * @param {HTMLDialogElement} dialog
 * @param {MouseEvent} event
 */
function onVeil(dialog, event) {
  const box = dialog.getBoundingClientRect();
  const { clientX: x, clientY: y } = event;
  return event.target === dialog && !(box.left <= x && x <= box.right && box.top <= y && y <= box.bottom);
}

/** @param {HTMLDialogElement} dialog */
function watch(dialog) {
  const key = `dialog-${(watched += 1)}`;
  /** @type {Opener} */
  let from = null;
  let pressed = false;
  dialog.addEventListener("pointerdown", (event) => {
    pressed = onVeil(dialog, event);
  });
  dialog.addEventListener("click", (event) => {
    if (pressed && onVeil(dialog, event)) dialog.close();
  });
  dialog.addEventListener("close", () => {
    // The event comes later than the close, and the dialog can be open again.
    if (dialog.open) return;
    popBack(key);
    const at = document.activeElement;
    const control = typeof from === "function" ? from() : from;
    if (at === document.body || dialog.contains(at)) control?.focus();
  });
  guardTaps(dialog, "data-id");
  /** @param {Opener} opener */
  const open = (opener) => {
    from = opener;
    for (const popover of /** @type {NodeListOf<HTMLElement>} */ (document.querySelectorAll("[popover]:not([popover=manual])"))) {
      if (popover.contains(dialog)) continue;
      for (const each of modals.keys()) if (popover.contains(each)) each.close();
      popover.hidePopover();
    }
    dialog.returnValue = "";
    dialog.showModal();
    modals.delete(dialog);
    modals.set(dialog, open);
    popBack(key);
    pushBack(key, () => dialog.close());
  };
  return open;
}

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const native = document.querySelector(COVERS);
  const walked = STEPS.filter((name) => !native || name === "flight");
  const step = walked.map((name) => steps.get(name)).find((each) => each?.open());
  const card = document.querySelector("dialog[closedby=none][open]");
  const top = step ?? (card ? undefined : [...modals.keys()].filter((each) => each.open).at(-1));
  if (!top && !card) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  top?.close();
}, true);
