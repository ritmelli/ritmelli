/**
 * The press that a command belongs to. A press of a finger, of the mouse or of a key belongs to the state the page
 * showed as it began, and what it does can come much later: as the finger lifts, as a held key repeats, from a timer or
 * after a reply. A page back in view shows the state of before until its first new one, so `send` lets a command go
 * only when its press is of now: a press on Pause that began on the old state could start a song that is paused by now.
 * - ofNow(): whether the press that acts now began on what the page has shown since it was last back in view.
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
/** @type {Set<number | string>} */
const acting = new Set();
let press = 0;
let lifted = 0;

/**
 * A press that the page did not see begin, such as a key held since another tab, counts as older than the first return.
 * @param {number | string} id
 */
function goesOn(id) {
  press = begun.get(id) ?? 0;
  acting.add(id);
}

/** @param {number | string} id */
function begins(id) {
  begun.delete(id);
  begun.set(id, mirror.returns);
  if (begun.size > KEPT) begun.delete([...begun.keys()][0]);
  goesOn(id);
}

/**
 * The change of a slider, and the click of a key or of a label, come right after the event that ends the press.
 * @param {number | string} id
 */
function ends(id) {
  goesOn(id);
  setTimeout(() => acting.delete(id));
}

/** A screen reader, a voice or a list of the system acts with no pointer and no key: a press that begins now. */
function byItself() {
  if (!acting.size) press = mirror.returns;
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

hear("pointerdown", (event) => begins(event.pointerId));
hear("pointermove", (event) => {
  if (event.buttons) goesOn(event.pointerId);
});
hear("pointerup", (event) => {
  lifted = event.pointerId;
  ends(lifted);
});
hear("pointercancel", (event) => ends(event.pointerId));
hear("keydown", (event) => (event.repeat ? goesOn : begins)(event.code));
hear("keyup", (event) => ends(event.code));
// Safari gives the click of a finger no pointerId. A press clicks once, and a screen reader can click with none before.
hear("click", (event) => {
  const id = event.pointerId ?? lifted;
  if (!event.detail || !begun.has(id)) return byItself();
  ends(id);
  begun.delete(id);
});
hear("beforeinput", byItself);
hear("input", byItself);
hear("change", byItself);
// The release of what is down as the page goes out of view can go to another page.
document.addEventListener("visibilitychange", () => acting.clear());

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
