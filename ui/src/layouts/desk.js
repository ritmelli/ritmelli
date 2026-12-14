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

/** @import { Tools } from "../main.js" */

const TOP = ["search", "pairing", "devices", "shutdown"];
const HERO = ["hero", "deck", "next_deck", "visor"];
const PANEL = ["mix", "mute", "effects", "queue"];
const OVER = ["welcome", "usage", "offline"];
const COMPACT = matchMedia("(max-width: 999.98px)");
const TABS = ["shelf", "quick", "mix"];
const SCROLLED_PX = 20;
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
 * The tabs of the compact window, below 1000 px, in the place of the tabs, as the approved prototype of the glass desk
 * draws them: a strip that sticks to the top of the column, with Shelf and its count, Quick sounds and Mix & voice on a
 * glass, Mute voice at their right and under them the place of the shelf order, #shelf-order, over what the open tab
 * shows. Mix & voice shows the other pieces of the side panel, on a glass of its own; Quick sounds shows nothing until
 * the piece of the quick sounds comes. The pill of the open tab slides to the tab clicked, and the column comes back to
 * where it was scrolled while that tab was last open, so the shelf shows again the records it showed; a tab not open
 * before opens at the scroll where the strip sticks, or as far as the column scrolls, with what it shows right under
 * the strip. While the column is scrolled the strip lies on a dark shade, and its height goes to --tabs-height, which
 * the column keeps clear over a control it scrolls to. As the window narrows, the tab that shows the focus opens and
 * the column scrolls to the focus, there or on the strip, once the desk has taken its new size, so it and an open
 * dialog stay shown; as it widens, a tab that has the focus hands it to the first control shown of what it opened. From
 * 1000 px only the shelf shows, and the pieces go back to the side panel.
 * @param {HTMLElement} column
 * @param {HTMLElement} place
 * @param {HTMLElement} panel
 * @param {Record<string, HTMLElement>} places
 * @param {Tools} tools
 */
function tabsIn(column, place, panel, places, { mirror, t }) {
  const strip = Object.assign(document.createElement("div"), { className: "tabs" });
  strip.innerHTML = `<div class="tab-row"><div class="tab-list glass-anchored" role="tablist"><span class="tab-pill"></span>
${TABS.map((name) => `<button type="button" role="tab" data-tab="${name}"></button>`).join("")}</div></div>
<div id="shelf-order"></div>`;
  const row = /** @type {HTMLElement} */ (strip.firstElementChild);
  const list = /** @type {HTMLElement} */ (row.firstElementChild);
  const pill = /** @type {HTMLElement} */ (list.firstElementChild);
  const buttons = [...list.querySelectorAll("button")];
  /** @type {Record<string, HTMLElement>} */
  const parts = { shelf: places.shelf, quick: document.createElement("div"), mix: document.createElement("div") };
  parts.mix.className = "mix-place glass-anchored";
  place.append(strip, ...Object.values(parts));
  refract(list, "anchored");
  refract(parts.mix, "anchored");
  /** @type {Record<string, number>} */
  const scrolled = {};
  let open = "shelf";
  const slide = (/** @type {boolean} */ animate) => {
    const { offsetWidth, offsetLeft } = buttons[TABS.indexOf(open)];
    Object.assign(pill.style, { transition: animate ? "" : "none", width: `${offsetWidth}px`, translate: `${offsetLeft}px` });
  };
  const lay = () => {
    for (const [name, part] of Object.entries(parts)) part.hidden = name !== (COMPACT.matches ? open : "shelf");
    for (const button of buttons) button.setAttribute("aria-selected", String(button.dataset.tab === open));
  };
  const move = () => {
    const compact = COMPACT.matches;
    for (const id of PANEL) (compact ? (id === "mute" ? row : parts.mix) : panel).moveBefore(places[id], null);
    const holder = compact && TABS.find((name) => parts[name].contains(document.activeElement));
    open = holder || open;
    lay();
    if (compact && place.contains(document.activeElement)) setTimeout(() => document.activeElement?.scrollIntoView({ block: "nearest" }));
  };
  list.addEventListener("focusout", (event) => {
    if (event.relatedTarget || list.checkVisibility()) return;
    const shown = open === "mix" ? PANEL.map((id) => places[id]) : [places.shelf];
    const controls = shown.flatMap((each) => /** @type {HTMLElement[]} */ ([...each.querySelectorAll("button, input")]));
    controls.find((each) => each.checkVisibility())?.focus();
  });
  list.addEventListener("click", (event) => {
    const name = event.target instanceof Element ? event.target.closest("button")?.dataset.tab : undefined;
    if (!name || name === open) return;
    scrolled[open] = column.scrollTop;
    const sticks = place.getBoundingClientRect().top - column.getBoundingClientRect().top + column.scrollTop;
    place.dataset.from = TABS.indexOf(name) > TABS.indexOf(open) ? "right" : "left";
    open = name;
    lay();
    slide(true);
    column.scrollTop = scrolled[name] ?? sticks;
  });
  new ResizeObserver(() => slide(false)).observe(list);
  new ResizeObserver(() => column.style.setProperty("--tabs-height", `${strip.offsetHeight}px`)).observe(strip);
  column.addEventListener("scroll", () => strip.toggleAttribute("data-scrolled", column.scrollTop > SCROLLED_PX));
  const draw = () => {
    const n = (mirror.state.library?.shelf.length ?? 0).toLocaleString(document.documentElement.lang);
    for (const button of buttons) {
      const text = t(`tabs.${button.dataset.tab}`, { n });
      if (button.textContent !== text) button.textContent = text;
    }
  };
  mirror.subscribe(draw);
  draw();
  COMPACT.addEventListener("change", move);
  move();
}

/**
 * The desk in two columns under its top: the left one holds the hero, the deck with its visor and the place of the
 * tabs, which holds the shelf, with the place of the dock under it, and the side panel holds the mixer, Mute voice, the
 * effects and the queue, on a glass fixed to the window that stays while the panel scrolls. Below 1000 px the desk is
 * one column, with no glass at its side, and the pieces of the side panel move to the tabs, keeping their focus and an
 * open dialog. The height of the hero goes to --hero-height, which the lid of the deck leaves. The window controls come
 * last, after the overlays.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const places = Object.fromEntries(
    [...TOP, ...HERO, "shelf", ...PANEL, ...OVER, "window"].map((id) => [id, Object.assign(document.createElement("section"), { id })]),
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
  const column = area("column", area("hero-place", ...pick(HERO)), tabs);
  const dock = area("dock-place");
  root.append(area("desk", area("top", ...pick(TOP)), column, glass, panel, dock), ...pick(OVER), places.window);
  refract(glass, "anchored");
  tabsIn(column, tabs, panel, places, tools);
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
  pressUnderFinger(root, PRESSABLE);
}
