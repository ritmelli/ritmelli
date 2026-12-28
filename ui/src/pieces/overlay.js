import { popBack, pushBack } from "./back.js";
import "./second_press.js";

const STEPS = /** @type {const} */ (["flight", "search", "slide", "pane"]);
/** The notice, as the sheets write it too. Its box throws as it is made when it does not match. */
export const NOTICE = "#notice";
const SHOWN_NOTICE = `${NOTICE}:popover-open:not([hidden])`;
const MODAL = "dialog:modal";
/**
 * The notice and a record in flight are popovers on the desk only to show over what is open. The notice takes no key,
 * and the record only Esc, through its step, so no key waits for them.
 */
const COVERS = `${MODAL}, :popover-open:not(${NOTICE}, .flying-record)`;
/** A card that takes no close request, such as the closing card. */
const CARD = "dialog[closedby=none]:modal";
const TYPED = [
  "textarea, select, [contenteditable=true]",
  "input:not([type=range], [type=checkbox], [type=radio], [type=button], [type=submit])",
].join(", ");
/** The double click of Windows as it comes, and how far apart Chrome still counts two taps of a finger as one. */
const DOUBLE_MS = 500;
const DOUBLE_PX = 4;
const DOUBLE_TAP_PX = 20;
const MENU_LEFT = 12;
const MENU_RIGHT = 16;
const MENU_TOP = 60;
const MENU_BOTTOM = 108;
const MENU_GAP = 4;
/** @type {Map<string, {open: () => boolean, close: () => void}>} */
const steps = new Map();
/** @typedef {HTMLElement | null | (() => HTMLElement | null | undefined)} Opener */
/** @type {WeakMap<HTMLDialogElement, (opener: Opener) => void>} */
const modals = new WeakMap();
/**
 * The dialogs of openModal, from the first to the last one that opened.
 * @type {Set<HTMLDialogElement>}
 */
const opened = new Set();
let belowNotice = new Set(opened);
document.addEventListener("beforetoggle", (event) => {
  if (event.target instanceof Element && event.target.matches(NOTICE)) belowNotice = new Set(opened);
}, true);
let watched = 0;
let openings = 0;
/** A pointerdown has no click count. Its time and place tell whether it follows a press across a change of dialogs. */
let last = { x: 0, y: 0, at: -Infinity, dialogs: "", stray: false };
/** Drop each later click of a fast run too, even if the stray press before it lost its click. */
let changed = false;
let touchTimer = 0;
let onNotice = false;

/**
 * Registers what the Escape key closes before the deck stops, walked in the order of STEPS. While a dialog or a popover
 * covers the page, only a record in flight goes back, and the key goes on to the browser, which closes the dialog or an
 * auto popover such as the record menu, and leaves open a dialog that takes no close request, such as the closing card.
 * The off card keeps the key from the browser, which then closes nothing. When the key went to the search field, the
 * field cancels it to keep its text, and the browser closes nothing. With one dialog over another, the key closes only
 * the one on top: the browser would close together the dialogs that opened with no click or key between them.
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
 * finds, as the dialog closes, the control to focus: the one that opened it, or one next to it. The second click of a
 * double click acts on nothing when a dialog opened or closed since the first one, and neither does its press, which
 * moves a slider, or takes the focus to a key of the dialog, where a Space would answer. second_press.js does so only
 * for a mouse, and only under what the first one closed. The close event comes a frame late, or only once the page is
 * seen again: by then the dialog can be open again, over one that was on top of it. So its entry of the history goes to
 * the top as it opens, and the back button closes the same dialog as Escape.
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
 * @param {Element | null} element
 * @param {MouseEvent} event
 */
function inside(element, event) {
  const box = element?.getBoundingClientRect();
  const { clientX: x, clientY: y } = event;
  return box && box.left <= x && x <= box.right && box.top <= y && y <= box.bottom;
}

/**
 * A notice above a modal is inert. Its presses would hit the veil or a control behind it. A dialog that opens
 * later sits above the notice and takes its own presses.
 * @param {MouseEvent} event
 */
function hitsNotice(event) {
  const dialog = event.target instanceof Element && event.target.closest("dialog");
  return Boolean(dialog && belowNotice.has(dialog) && inside(document.querySelector(SHOWN_NOTICE), event));
}

/** @param {HTMLDialogElement} dialog */
function watch(dialog) {
  const key = `dialog-${(watched += 1)}`;
  /** @type {Opener} */
  let from = null;
  const onVeil = (/** @type {MouseEvent} */ event) => event.target === dialog && !inside(dialog, event);
  let pressed = false;
  dialog.addEventListener("pointerdown", (event) => {
    pressed = onVeil(event);
  });
  dialog.addEventListener("click", (event) => {
    if (pressed && onVeil(event)) dialog.close();
  });
  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    popBack(key);
    const at = document.activeElement;
    const control = typeof from === "function" ? from() : from;
    if (at === document.body || dialog.contains(at)) control?.focus();
  });
  /** @param {Opener} opener */
  const open = (opener) => {
    from = opener;
    openings += 1;
    belowNotice.delete(dialog);
    opened.delete(dialog);
    opened.add(dialog);
    dialog.showModal();
    popBack(key);
    pushBack(key, () => dialog.close());
  };
  modals.set(dialog, open);
  return open;
}

/** Enter may repeat on the page only if no dialog was open at the press or has opened since. */
let openingsAtEnter = -1;
document.addEventListener("keydown", (event) => {
  const enter = event.key === "Enter";
  const inDialog = enter && Boolean(document.querySelector(MODAL));
  if (enter && !event.repeat) openingsAtEnter = inDialog ? -1 : openings;
  if (event.repeat && (event.key === "Escape" || inDialog || (enter && openingsAtEnter !== openings))) {
    event.preventDefault();
    event.stopImmediatePropagation();
    return;
  }
  if (event.key !== "Escape") return;
  const native = document.querySelector(COVERS);
  const walked = STEPS.filter((name) => !native || name === "flight");
  const dialogs = [...opened].filter((each) => each.open);
  const over = dialogs.length > 1 && !document.querySelector(CARD) ? dialogs.at(-1) : undefined;
  const step = walked.map((name) => steps.get(name)).find((each) => each?.open()) ?? over;
  if (!step) return;
  event.preventDefault();
  event.stopImmediatePropagation();
  step.close();
}, true);

/** @param {TouchEvent} event */
function cancelStray(event) {
  if (last.stray) event.preventDefault();
}

/**
 * A finger moves a slider by its touch events, so the touchstart of its stray press is cancelled too. That takes a
 * listener that was there before the finger landed, and each scroll waits for the page while it is there: a finger that
 * presses over a dialog, or whose press is stray, brings it for the next press, and it leaves after DOUBLE_MS.
 */
document.addEventListener("pointerdown", (event) => {
  const { clientX: x, clientY: y, timeStamp: at } = event;
  const open = document.querySelectorAll(MODAL).length;
  const dialogs = `${openings} ${open}`;
  const near = event.pointerType === "touch" ? DOUBLE_TAP_PX : DOUBLE_PX;
  const second = at - last.at < DOUBLE_MS && Math.hypot(x - last.x, y - last.y) <= near;
  changed = dialogs !== last.dialogs || (second && last.stray);
  last = { x, y, at, dialogs, stray: second && changed };
  onNotice = hitsNotice(event);
  if (last.stray || onNotice) event.stopImmediatePropagation();
  if (event.pointerType !== "touch" || !(open || last.stray)) return;
  document.addEventListener("touchstart", cancelStray, { capture: true, passive: false });
  clearTimeout(touchTimer);
  touchTimer = setTimeout(() => document.removeEventListener("touchstart", cancelStray, true), DOUBLE_MS);
}, true);

for (const type of /** @type {const} */ (["mousedown", "click"])) {
  document.addEventListener(type, (event) => {
    if (!event.detail) return;
    // Chrome can count a stray tap as a first click when a dialog opens between taps.
    const repeated = last.stray || (changed && event.detail > 1);
    if (!repeated && !onNotice && !hitsNotice(event)) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
}
