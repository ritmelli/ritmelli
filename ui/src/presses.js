/**
 * The press that a command belongs to. A press of a finger, of the mouse or of a key belongs to the state the page
 * showed as it began, and what it does can come much later: as the finger lifts, as a held key repeats, from a timer or
 * after a reply. A page back in view shows the state of before until its first new one, so `send` lets a command go
 * only when its press is of now: a press on Pause that began on the old state could start a song that is paused by now.
 * - ofNow(): whether no first new state of a return into view has come since the press that acts now began.
 * - ofPress(fn): fn for a timer or a reply. It runs as a part of the press that asks for it, whatever is pressed
 *   meanwhile.
 * - alone(fn): runs fn as what the page does by itself, which no press before it holds back.
 */

import { mirror } from "./mirror.js";

/** Many more than the fingers and the keys that can be down at once. */
const KEPT = 64;

/**
 * The mirror.returns at which each press began, by the id of its pointer or the code of its key.
 * @type {Map<number | string, number>}
 */
const begun = new Map();
/**
 * What each pointer that is down, or that just lifted, went down on.
 * @type {Map<number, EventTarget | null>}
 */
const landed = new Map();
/**
 * The press that confirmed each dialog, until it says that it closed.
 * @type {WeakMap<EventTarget, number>}
 */
const confirmed = new WeakMap();
let press = 0;
/** @type {number | string} */
let last = 0;
let lifted = 0;
let live = false;

/**
 * A press that the page did not see begin, such as a key held since another tab, counts as older than the first return.
 * What the browser makes of an event of a press, such as the click of a key, comes before any timer: `live` until then.
 * @param {number | string} id
 */
function goesOn(id) {
  press = begun.get(id) ?? 0;
  last = id;
  live = true;
  setTimeout(() => { live = false; });
}

/** @param {number | string} id */
function begins(id) {
  begun.delete(id);
  begun.set(id, mirror.returns);
  if (begun.size > KEPT) begun.delete([...begun.keys()][0]);
  goesOn(id);
}

/**
 * The change of a slider comes right after its finger lifts.
 * @param {number} id
 */
function ends(id) {
  goesOn(id);
  setTimeout(() => landed.delete(id));
}

/** A screen reader, a voice or a list of the system acts with no pointer and no key: a press that begins now. */
function byItself() {
  if (!live) press = mirror.returns;
}

/**
 * A slider that moves names no finger, and with two fingers down the last one to move can be the other one. A key moves
 * it right after its own event.
 * @param {Event} event
 */
function changes({ target }) {
  const ofKey = typeof last === "string";
  const [id] = ofKey ? [] : [...landed.keys()].filter((each) => landed.get(each) === target);
  if (id === undefined) byItself();
  else goesOn(id);
}

/**
 * Hears the event before any piece. One that the page dispatches is a part of the press that made it do so.
 * @template {keyof WindowEventMap} Name
 * @param {Name} name
 * @param {(event: WindowEventMap[Name]) => void} fn
 */
function hear(name, fn) {
  addEventListener(name, (event) => {
    if (event.isTrusted) fn(event);
  }, true);
}

hear("pointerdown", (event) => {
  // With no other finger down, one that is still kept lifted where the page could not hear it.
  if (event.isPrimary) landed.clear();
  landed.set(event.pointerId, event.target);
  begins(event.pointerId);
});
hear("pointermove", (event) => {
  if (event.buttons) goesOn(event.pointerId);
});
hear("pointerup", (event) => {
  lifted = event.pointerId;
  ends(lifted);
});
hear("pointercancel", (event) => ends(event.pointerId));
hear("keydown", (event) => (event.repeat ? goesOn : begins)(event.code));
hear("keypress", (event) => goesOn(event.code));
hear("keyup", (event) => goesOn(event.code));
// Safari gives the click of a finger no pointerId. A press clicks once, and a screen reader can click with none before.
hear("click", (event) => {
  const id = event.pointerId ?? lifted;
  if (!event.detail || !begun.has(id)) return byItself();
  goesOn(id);
  begun.delete(id);
});
hear("beforeinput", byItself);
hear("input", changes);
hear("change", changes);
// A dialog says that it closed some time after its form is sent, and another press can come in between.
hear("submit", ({ target }) => {
  const dialog = /** @type {HTMLFormElement} */ (target).closest("dialog");
  if (dialog) confirmed.set(dialog, press);
});
hear("close", ({ target }) => {
  const dialog = /** @type {HTMLDialogElement} */ (target);
  press = confirmed.get(dialog) ?? press;
  confirmed.delete(dialog);
});

export function ofNow() {
  return press === mirror.returns;
}

/**
 * @template T
 * @param {number} its
 * @param {() => T} fn
 */
function as(its, fn) {
  const before = press;
  press = its;
  try {
    return fn();
  } finally {
    press = before;
  }
}

/**
 * @template T
 * @param {() => T} fn
 */
export function alone(fn) {
  return as(mirror.returns, fn);
}

/**
 * @template {unknown[]} Given
 * @template T
 * @param {(...given: Given) => T} fn
 * @returns {(...given: Given) => T}
 */
export function ofPress(fn) {
  const its = press;
  return (...given) => as(its, () => fn(...given));
}
