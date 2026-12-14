import { mount as deck } from "../pieces/deck/piece.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as dock } from "../pieces/dock/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { mount as hero } from "../pieces/hero/piece.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as mute } from "../pieces/mute/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { mount as pairing } from "../pieces/pairing/piece.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { mount as queue } from "../pieces/queue/piece.js";
import { refract } from "../pieces/refraction.js";
import { mount as search } from "../pieces/search/piece.js";
import "../pieces/sheen.js";
import { mount as shelf } from "../pieces/shelf/piece.js";
import { mount as shutdown } from "../pieces/shutdown/piece.js";
import { mount as usage } from "../pieces/usage/piece.js";
import { mount as welcome } from "../pieces/welcome/piece.js";
import { mount as windowControls } from "../pieces/window/piece.js";
import { mount as youtubeDown } from "../pieces/youtube_down/piece.js";

/** @import { Tools } from "../main.js" */

const CAPSULE = ["devices", "pairing"];
const TOP = ["search", ...CAPSULE, "shutdown"];
const HERO = ["hero", "deck"];
const PANEL = ["mix", "mute", "effects"];
const BOTTOM = ["dock", "queue"];
const OVER = ["welcome", "usage", "offline"];
const COMPACT = matchMedia("(max-width: 999.98px)");
const SEARCH_WIDEST = 600;
const SEARCH_MARGIN = 24;
const FADE_AFTER = 20;

const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("desk-columns.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/**
 * Locks the open search to its pill in the top: it opens at the top of the pill, with its field in the place and the
 * size of the pill. It is 600 px wide and centered on the pill where that keeps it 24 px from the left of the window
 * and 24 px clear of the side panel. Else it starts at the left of the pill, at most 600 px wide, and ends no nearer
 * than 24 px to the panel. In the compact window it is the width of the window less 24 px on each side. It measures as
 * it opens, since the keys beside the pill can move it with no change of size, and again as the top or the pill
 * resize. While it is open, the rest of the desk is inert.
 * @param {HTMLElement} place
 * @param {HTMLElement} panel
 * @param {HTMLElement[]} under
 */
function lockSearch(place, panel, under) {
  const pill = /** @type {HTMLElement} */ (place.querySelector(".pill"));
  const measure = () => {
    const { left, top, width } = pill.getBoundingClientRect();
    const room = panel.getBoundingClientRect().left - SEARCH_MARGIN;
    const centered = left + width / 2 - SEARCH_WIDEST / 2;
    const fits = centered >= SEARCH_MARGIN && centered + SEARCH_WIDEST <= room;
    const from = COMPACT.matches ? SEARCH_MARGIN : fits ? centered : left;
    const wide = COMPACT.matches ? innerWidth - 2 * SEARCH_MARGIN : Math.min(SEARCH_WIDEST, room - from);
    const sizes = { top, left: from, width: wide, "field-inset": left - from, "field-width": width };
    for (const [name, size] of Object.entries(sizes)) place.style.setProperty(`--search-${name}`, `${size}px`);
  };
  const resized = new ResizeObserver(measure);
  resized.observe(pill);
  resized.observe(/** @type {HTMLElement} */ (place.parentElement));
  new MutationObserver(() => {
    measure();
    for (const each of under) each.inert = place.hasAttribute("data-open");
  }).observe(place, { attributeFilter: ["data-open"] });
}

/**
 * The desk in two columns under its top: the left one holds the alert of YouTube down, the hero, the deck, the place
 * of the tabs and the shelf, with the dock over its bottom, whose queue button opens the queue as a popover, and the
 * side panel holds the mixer, Mute voice and the effects, on a glass fixed to the window that stays while the panel
 * scrolls. Below 1000 px the desk is one column, with no glass, and the pieces of the side panel move to the place of
 * the tabs, keeping their focus and an open dialog. The heights of the hero, of the dock and of the open queue go to
 * --hero-height, --dock-height and --queue-height, the last also as the queue opens: the lid of the deck leaves the
 * first two, and the notice rises above the dock and the open queue. While the hero shows a track, the alert lies over
 * its text, where it is measured here, and the hero makes room for it; else the alert sits above the hero, and the
 * room it takes there with the gap under it goes to --alert-room, which the lid leaves too. The top holds the name
 * Ritmelli, the search pill, and the capsule of the devices and the phone, a glass fixed to the window whose two keys
 * show their icon with the sheen and keep their name for a screen reader, with Shut down beside it. The height of the
 * top goes to --window-top on the root of the page, the height of the drag region of the window, and the column marks
 * when it has scrolled more than FADE_AFTER px, for the fade under the top. The window controls come last, after the
 * overlays.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const ids = [...TOP, "youtube_down", ...HERO, "shelf", ...PANEL, ...BOTTOM, ...OVER, "window"];
  const places = Object.fromEntries(ids.map((id) => [id, Object.assign(document.createElement("section"), { id })]));
  const pick = (/** @type {string[]} */ ids) => ids.map((id) => places[id]);
  const area = (/** @type {string} */ className, /** @type {HTMLElement[]} */ ...inside) => {
    const made = Object.assign(document.createElement("div"), { className });
    made.append(...inside);
    return made;
  };
  const tabs = area("tabs-place");
  const panel = area("side-panel", ...pick(PANEL));
  const glass = area("panel-glass glass-anchored");
  const heroPlace = area("hero-place", ...pick(HERO));
  const column = area("column", places.youtube_down, heroPlace, tabs, places.shelf);
  const bottom = area("dock-place", ...pick(BOTTOM));
  const capsule = area("capsule glass-anchored", ...pick(CAPSULE));
  const wordmark = Object.assign(area("wordmark"), { textContent: "Ritmelli" });
  const top = area("top", wordmark, places.search, area("top-right", capsule, places.shutdown));
  root.append(area("desk", top, column, glass, panel, bottom), ...pick(OVER), places.window);
  refract(glass, "anchored");
  refract(capsule, "anchored");
  new ResizeObserver(() => document.documentElement.style.setProperty("--window-top", `${top.offsetHeight}px`)).observe(top);
  column.addEventListener("scroll", () => column.toggleAttribute("data-scrolled", column.scrollTop > FADE_AFTER));
  deck(places.deck, tools);
  devices(places.devices, tools);
  dock(places.dock, tools);
  effects(places.effects, tools);
  hero(places.hero, tools);
  const measure = (/** @type {string} */ name, /** @type {HTMLElement} */ place) =>
    document.body.style.setProperty(`--${name}-height`, `${place.offsetHeight}px`);
  for (const [name, place] of Object.entries({ hero: places.hero, dock: places.dock, queue: places.queue })) {
    new ResizeObserver(() => measure(name, place)).observe(place);
  }
  mix(places.mix, tools);
  mute(places.mute, tools);
  offline(places.offline, tools);
  pairing(places.pairing, tools);
  queue(places.queue, tools);
  places.queue.popover = "auto";
  const [opener, nextUp] = [".queue", ".next-up"].map((name) => /** @type {HTMLButtonElement} */ (places.dock.querySelector(name)));
  opener.popoverTargetElement = nextUp.popoverTargetElement = places.queue;
  const noticeBox = /** @type {HTMLElement} */ (document.querySelector("#notice"));
  noticeBox.popover = "manual";
  const raise = () => [false, !noticeBox.hidden].forEach((on) => noticeBox.togglePopover(on));
  new MutationObserver(raise).observe(noticeBox, { attributeFilter: ["hidden"], childList: true, subtree: true });
  places.queue.addEventListener("toggle", () => {
    opener.setAttribute("aria-expanded", String(places.queue.matches(":popover-open")));
    measure("queue", places.queue);
  });
  search(places.search, tools);
  lockSearch(places.search, panel, [...pick(TOP.filter((id) => id !== "search")), column, panel, bottom]);
  shelf(places.shelf, tools);
  shutdown(places.shutdown, tools);
  welcome(places.welcome, tools);
  usage(places.usage, tools);
  windowControls(places.window, tools);
  youtubeDown(places.youtube_down, tools);
  const alert = places.youtube_down;
  const text = /** @type {HTMLElement} */ (places.hero.querySelector(".hero-info"));
  const placed = new ResizeObserver(() => {
    const over = !alert.hidden && text.checkVisibility();
    alert.toggleAttribute("data-over", over);
    places.hero.toggleAttribute("data-room", over);
    const at = { top: text.offsetTop, left: text.offsetLeft, width: text.offsetWidth };
    for (const [name, size] of Object.entries(at)) root.style.setProperty(`--alert-${name}`, `${size}px`);
    places.hero.style.setProperty("--hero-room", `${alert.offsetHeight}px`);
    root.style.setProperty("--alert-room", `${over || alert.hidden ? 0 : heroPlace.offsetTop - alert.offsetTop}px`);
  });
  placed.observe(alert);
  placed.observe(places.hero);
  for (const key of capsule.querySelectorAll("#devices > .open, #pairing-open")) {
    key.classList.add("sheen");
    /** @type {HTMLElement} */ (key.querySelector(":scope > [data-text]")).classList.add("sr");
  }
  const move = () => {
    const place = COMPACT.matches ? tabs : panel;
    for (const piece of pick(PANEL)) place.moveBefore(piece, null);
  };
  COMPACT.addEventListener("change", move);
  move();
  pressUnderFinger(root, PRESSABLE);
}
