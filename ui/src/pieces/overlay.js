import { popBack, pushBack } from "./back.js";

const STEPS = /** @type {const} */ (["flight", "search", "slide", "pane"]);
const MODAL = "dialog:modal";
/** The notice is a popover on the desk only to show over what is open, and takes no key, so no key waits for it. */
const COVERS = `${MODAL}, :popover-open:not(#notice)`;
const TAKERS = "dialog:modal, :popover-open:not(#notice)";
const TYPED = [
  "textarea, select, [contenteditable=true]",
  "input:not([type=range], [type=checkbox], [type=radio], [type=button], [type=submit])",
].join(", ");
const MENU_LEFT = 12;
const MENU_RIGHT = 16;
const MENU_TOP = 60;
const MENU_BOTTOM = 108;
/** @type {Map<string, {open: () => boolean, close: () => void}>} */
const steps = new Map();
/** @typedef {HTMLElement | null | (() => HTMLElement | null | undefined)} Opener */
/** @type {WeakMap<HTMLDialogElement, (opener: Opener) => void>} */
const modals = new WeakMap();
let watched = 0;

/**
 * Registers what the Escape key closes before the deck stops, walked in the order of STEPS. While a dialog or a popover
 * covers the page, only a record in flight goes back, and the key goes on to the browser, which closes the dialog or an
 * auto popover such as the record menu, and leaves open a dialog that takes no close request, such as the closing card.
 * The off card keeps the key from the browser, which then closes nothing. When the key went to the search field, the
 * field cancels it to keep its text, and the browser closes nothing.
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
 * Whether the browser keeps what a key does: a dialog or a popover other than the notice is open, whose controls take
 * the key, or the key went to a text field.
 * @param {EventTarget | null} target
 */
export function browserKeeps(target) {
  return Boolean(document.querySelector(TAKERS)) || typed(target);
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
 * @param {HTMLDialogElement} dialog
 * @param {Opener} opener
 */
export function openModal(dialog, opener) {
  (modals.get(dialog) ?? watch(dialog))(opener);
}

/**
 * Opens a menu, a popover, at a point of the window, as the approved prototype opens its record menu: its top left
 * corner at the point, moved as little as it takes to keep it 12 px from the left of the window, 16 px from its right,
 * 60 px from its top and 108 px from its bottom, where the prototype keeps it above its dock. A menu taller than that
 * room keeps the margin at its bottom. The control it belongs to is its source, so the Tab key goes from that control
 * into the menu.
 * @param {HTMLElement} box
 * @param {number} x
 * @param {number} y
 * @param {HTMLElement} source
 */
export function openMenu(box, x, y, source) {
  box.showPopover({ source });
  const { width, height } = box.getBoundingClientRect();
  box.style.left = `${Math.min(innerWidth - MENU_RIGHT - width, Math.max(MENU_LEFT, x))}px`;
  box.style.top = `${Math.min(innerHeight - MENU_BOTTOM - height, Math.max(MENU_TOP, y))}px`;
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
    popBack(key);
    const at = document.activeElement;
    const control = typeof from === "function" ? from() : from;
    if (at === document.body || dialog.contains(at)) control?.focus();
  });
  /** @param {Opener} opener */
  const open = (opener) => {
    from = opener;
    dialog.showModal();
    pushBack(key, () => dialog.close());
  };
  modals.set(dialog, open);
  return open;
}

document.addEventListener("keydown", (event) => {
  if (event.key !== "Escape") return;
  const native = document.querySelector(COVERS);
  const walked = STEPS.filter((name) => !native || name === "flight");
  const step = walked.map((name) => steps.get(name)).find((each) => each?.open());
  if (!step) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  step.close();
}, true);
