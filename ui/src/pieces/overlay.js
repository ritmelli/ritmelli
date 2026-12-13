import { popBack, pushBack } from "./back.js";

const STEPS = /** @type {const} */ (["flight", "stage", "search"]);
export const MODAL = "dialog:modal, #offline:not([hidden])";
const COVERS = `${MODAL}, :popover-open`;
const TYPED = [
  "textarea, select, [contenteditable=true]",
  "input:not([type=range], [type=checkbox], [type=radio], [type=button], [type=submit])",
].join(", ");
/** @type {Map<string, {open: () => boolean, close: () => void}>} */
const steps = new Map();
/** @type {WeakMap<HTMLDialogElement, (opener: HTMLElement | null) => void>} */
const modals = new WeakMap();
let watched = 0;

/**
 * Registers what the Escape key closes before the deck stops, walked in the order of STEPS. While a dialog, a popover
 * or the off card covers the page, only a record in flight goes back, and the browser closes the dialog or popover.
 * @param {(typeof STEPS)[number]} step
 * @param {() => boolean} open
 * @param {() => void} close
 */
export function onEscape(step, open, close) {
  steps.set(step, { open, close });
}

/**
 * Whether the keys of the page wait: something covers the page, or the key went to a text field.
 * @param {EventTarget | null} [target]
 */
export function covered(target = null) {
  const open = STEPS.some((step) => step !== "flight" && steps.get(step)?.open());
  return Boolean(document.querySelector(COVERS)) || open || (target instanceof Element && target.closest(TYPED) !== null);
}

/**
 * Opens a dialog over the page: a click on its veil or the back button of Android closes it, and when it closes with
 * the focus fallen to the page, the focus goes back to the control that opened it, such as the button of a menu.
 * @param {HTMLDialogElement} dialog
 * @param {HTMLElement | null} opener
 */
export function openModal(dialog, opener) {
  (modals.get(dialog) ?? watch(dialog))(opener);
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
  /** @type {HTMLElement | null} */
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
    if (document.activeElement === document.body) from?.focus();
  });
  /** @param {HTMLElement | null} opener */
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
