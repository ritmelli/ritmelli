import { mount as deck } from "../pieces/deck/piece.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { mount as hero } from "../pieces/hero/piece.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as mute } from "../pieces/mute/piece.js";
import { mount as nextDeck } from "../pieces/next_deck/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { mount as pairing } from "../pieces/pairing/piece.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { mount as queue } from "../pieces/queue/piece.js";
import { refract } from "../pieces/refraction.js";
import { mount as search } from "../pieces/search/piece.js";
import { mount as shelf } from "../pieces/shelf/piece.js";
import { mount as shutdown } from "../pieces/shutdown/piece.js";
import { mount as usage } from "../pieces/usage/piece.js";
import { mount as visor } from "../pieces/visor/piece.js";
import { mount as welcome } from "../pieces/welcome/piece.js";
import { mount as windowControls } from "../pieces/window/piece.js";
import { mount as youtubeDown } from "../pieces/youtube_down/piece.js";

/** @import { Tools } from "../main.js" */

const TOP = ["search", "pairing", "devices", "shutdown"];
const HERO = ["hero", "deck", "next_deck", "visor"];
const PANEL = ["mix", "mute", "effects", "queue"];
const OVER = ["welcome", "usage", "offline"];
const COMPACT = matchMedia("(max-width: 999.98px)");
const SEARCH_WIDEST = 600;
const SEARCH_MARGIN = 24;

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
 * The desk in two columns under its top: the left one holds the alert of YouTube down, the hero, the deck with its
 * visor, the place of the tabs and the shelf, with the place of the dock under it, and the side panel holds the mixer,
 * Mute voice, the effects and the queue, on a glass fixed to the window that stays while the panel scrolls. Below
 * 1000 px the desk is one column, with no glass, and the pieces of the side panel move to the place of the tabs,
 * keeping their focus and an open dialog. The height of the hero goes to --hero-height, which the lid of the deck
 * leaves. While the hero shows a track, the alert lies over its text, where it is measured here, and the hero makes
 * room for it; else the alert sits above the hero, and the room it takes there with the gap under it goes to
 * --alert-room, which the lid leaves too. The window controls come last, after the overlays.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const places = Object.fromEntries(
    [...TOP, "youtube_down", ...HERO, "shelf", ...PANEL, ...OVER, "window"].map((id) => [id, Object.assign(document.createElement("section"), { id })]),
  );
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
  const dock = area("dock-place");
  root.append(area("desk", area("top", ...pick(TOP)), column, glass, panel, dock), ...pick(OVER), places.window);
  refract(glass, "anchored");
  deck(places.deck, tools);
  devices(places.devices, tools);
  effects(places.effects, tools);
  hero(places.hero, tools);
  new ResizeObserver(() => root.style.setProperty("--hero-height", `${places.hero.offsetHeight}px`)).observe(places.hero);
  mix(places.mix, tools);
  mute(places.mute, tools);
  nextDeck(places.next_deck, tools);
  offline(places.offline, tools);
  pairing(places.pairing, tools);
  queue(places.queue, tools);
  search(places.search, tools);
  lockSearch(places.search, panel, [...pick(TOP.filter((id) => id !== "search")), column, panel, dock]);
  shelf(places.shelf, tools);
  shutdown(places.shutdown, tools);
  welcome(places.welcome, tools);
  usage(places.usage, tools);
  visor(places.visor, tools);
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
  const move = () => {
    const place = COMPACT.matches ? tabs : panel;
    for (const piece of pick(PANEL)) place.moveBefore(piece, null);
  };
  COMPACT.addEventListener("change", move);
  move();
  pressUnderFinger(root, PRESSABLE);
}
