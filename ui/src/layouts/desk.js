import { box as noticeBox } from "../notice.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as dock } from "../pieces/dock/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { mount as hero } from "../pieces/hero/piece.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as mute } from "../pieces/mute/piece.js";
import { mount as offer } from "../pieces/offer/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { mount as pairing } from "../pieces/pairing/piece.js";
import { partOf } from "../pieces/part.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { mount as queue } from "../pieces/queue/piece.js";
import { mount as quick } from "../pieces/quick/piece.js";
import { refract } from "../pieces/refraction.js";
import { mount as search } from "../pieces/search/piece.js";
import { mount as session } from "../pieces/session/piece.js";
import "../pieces/sheen.js";
import { mount as shelf } from "../pieces/shelf/piece.js";
import { mount as shutdown } from "../pieces/shutdown/piece.js";
import { mount as unsaved } from "../pieces/unsaved/piece.js";
import { mount as usage } from "../pieces/usage/piece.js";
import { mount as welcome } from "../pieces/welcome/piece.js";
import { mount as windowControls } from "../pieces/window/piece.js";
import { mount as youtubeDown } from "../pieces/youtube_down/piece.js";

/** @import { Tools } from "../main.js" */

const CAPSULE = ["devices", "pairing"];
const TOP = ["search", ...CAPSULE, "shutdown"];
const PANEL = ["mix", "mute", "quick", "effects"];
const BOTTOM = ["dock", "queue"];
const OVER = ["welcome", "usage", "offer", "offline"];
const COMPACT = matchMedia("(max-width: 999.98px)");
const SHORT = matchMedia("(max-height: 780px)");
const TABS = ["shelf", "quick", "mix"];
const SCROLLED_PX = 20;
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
 * and 24 px clear of the side panel. Else it moves left only as far as that clearance needs, never past the margin at
 * the left of the window, and is narrower only where the two margins leave less room. In the compact window it is the
 * width of the window less 24 px on each side. It measures as it opens, since the keys beside the pill can move it with
 * no change of size, and again as the top or the pill resize. While it is open, the rest of the desk is inert, except
 * the alert of changes not saved.
 * @param {HTMLElement} place
 * @param {HTMLElement} pill
 * @param {HTMLElement} panel
 * @param {HTMLElement[]} under
 */
function lockSearch(place, pill, panel, under) {
  const measure = () => {
    const { left, top, width } = pill.getBoundingClientRect();
    const room = panel.getBoundingClientRect().left - SEARCH_MARGIN;
    const centered = left + width / 2 - SEARCH_WIDEST / 2;
    const from = Math.max(SEARCH_MARGIN, Math.min(centered, room - SEARCH_WIDEST));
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

/** How far below the top of the column the top of a place sits, as the column shows it now. */
const below = (/** @type {HTMLElement} */ place, /** @type {HTMLElement} */ column) =>
  place.getBoundingClientRect().top - column.getBoundingClientRect().top;

/**
 * The tabs of the compact window, below 1000 px, in the place of the tabs, as the approved prototype of the glass desk
 * draws them: a strip that sticks to the top of the column, with Shelf and its count, Quick sounds and Mix & voice on a
 * glass, Mute voice at their right and under them the place of the shelf order, #shelf-order, over what the open tab
 * shows. Quick sounds shows the quick sounds, and Mix & voice the other pieces of the side panel, on a glass of its
 * own. The pill of the open tab slides to the tab clicked, and the column comes back to where it was scrolled while
 * that tab was last open. The shelf order comes back before the scroll is restored, so its height does not shift
 * the records again. Each tab first opens where the strip sticks or as far as the column scrolls. Measure after
 * opening since Mix & voice sits closer to the hero. The scrolled strip has a dark shade and sets --tabs-height, which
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
  strip.innerHTML = `<div class="tab-row"><div class="tab-list glass-anchored"><span class="tab-pill"></span>
${TABS.map((name) => `<button type="button" data-tab="${name}"></button>`).join("")}</div></div>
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
    for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset.tab === open));
  };
  const move = () => {
    const compact = COMPACT.matches;
    /** @type {Record<string, HTMLElement>} */
    const tabbed = { mute: row, quick: parts.quick };
    for (const id of PANEL) (compact ? tabbed[id] ?? parts.mix : panel).moveBefore(places[id], null);
    const holder = compact && TABS.find((name) => parts[name].contains(document.activeElement));
    open = holder || open;
    lay();
    if (compact && place.contains(document.activeElement)) setTimeout(() => document.activeElement?.scrollIntoView({ block: "nearest" }));
  };
  list.addEventListener("focusout", (event) => {
    if (event.relatedTarget || list.checkVisibility()) return;
    const shown = open === "mix" ? PANEL.map((id) => places[id]) : [places[open]];
    const controls = shown.flatMap((each) => /** @type {HTMLElement[]} */ ([...each.querySelectorAll("button, input")]));
    controls.find((each) => each.checkVisibility())?.focus();
  });
  const shade = (/** @type {number} */ top) => strip.toggleAttribute("data-scrolled", top > SCROLLED_PX);
  list.addEventListener("click", (event) => {
    const name = event.target instanceof Element ? event.target.closest("button")?.dataset.tab : undefined;
    if (!name || name === open) return;
    scrolled[open] = column.scrollTop;
    place.dataset.from = TABS.indexOf(name) > TABS.indexOf(open) ? "right" : "left";
    open = name;
    lay();
    slide(true);
    if (name === "shelf") shade(scrolled[name]);
    column.scrollTop = scrolled[name] ?? below(place, column) + column.scrollTop;
    shade(column.scrollTop);
  });
  new ResizeObserver(() => slide(false)).observe(list);
  new ResizeObserver(() => column.style.setProperty("--tabs-height", `${strip.offsetHeight}px`)).observe(strip);
  column.addEventListener("scroll", () => shade(column.scrollTop));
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
 * The desk in two columns under its top: the left one holds its two alerts, the hero and the place of the
 * tabs, which holds the shelf, with the dock over its bottom, whose queue button opens the queue as a popover of
 * floating glass, which the search shuts as it opens, and the side panel holds the mixer, Mute voice, the quick sounds
 * and the effects, on a glass fixed to the window that stays while the panel scrolls. Below 1000 px the desk is one
 * column, with no glass at its side, and the pieces of the side panel move to the tabs, keeping their focus and an open
 * dialog. The heights of the dock and of the open queue go to --dock-height and --queue-height, the last also as the
 * queue opens: the notice rises above the dock and the open queue. The browser shuts the queue for a press outside it,
 * but not on a key that targets it, so the key of the notice targets it while it is open, to show what already shows.
 * The height of a notice of one line, its key within its edges as the sheet of the notice sets them, goes to
 * --notice-height, for the room the open queue leaves it under the top. The alert of a session sits above the one of
 * YouTube down. In a wide window while the text of the hero shows, the one of YouTube down lies over it, where it is
 * measured here, and the hero makes room for it. In a compact window or while that text is hidden, it sits above the
 * hero. So it does in a window up to 780 px high under a second warning or the alert of a session: over the hero, the
 * open queue would cover its keys.
 * The height by which the hero, measured with nothing
 * taken off, passes the top of the dock with the column at its top goes to --live-short on the hero: while the tracks
 * cross, the live transition takes it off its covers, so the hero ends above the dock with its visor. Where that
 * height, with the error of the deck in the lines its place gives it, passes the side of the cover going out, all the
 * covers can give up, or passes the dock at all while no tracks cross, the hero is marked with data-short, which keeps
 * the error beside the title or under the live heading to one line, and measured again. The hero takes the mark off
 * when the error takes a new text. The text beside the cover is watched too, since the cover can keep the hero as tall
 * while a shorter song makes room for the error, and so is the place of the dock, which the alert of changes not saved
 * lifts. In the compact window the strip of the tabs, right under the hero, can reach the dock, which lies over it.
 * The top holds the name Ritmelli, the search pill, and the capsule of the
 * devices and the phone, a glass fixed to the window whose two keys show their icon with the sheen and keep their name
 * for a screen reader, with Shut down beside it. The height of the top goes to --window-top on the root of the page,
 * the height of the drag region of the window, and the column marks when it has scrolled more than FADE_AFTER px, for
 * the fade under the top. The window controls come last, after the overlays.
 * The warning of a file of the shelf that did not open sits first in the column. One thing lies over the hero at a
 * time. The warning lies over the hero while its normal text shows, both alerts of the column are hidden
 * and the whole text of the warning fits the room the hero
 * keeps above its text, and the hero then takes data-alert; else it sits at the top of the column and moves down what
 * the column holds under it, as the alert does above the hero. Where it lies is measured again as the warning, the hero
 * or the alert change size and as a font loads, since over the hero its box keeps the height of the room while its text
 * grows, and once the alert is placed, also as the hero shows or hides any of its parts and as an alert shows or
 * hides, with no wait for a frame: the alert and the warning then move in the measure of that change, so the column
 * does not clamp its scroll between them. Its observer of a size is made before the one of the alert, and those run in
 * the order they were made, so the alert then measures the text of the hero without data-alert. The warning or the
 * alert moving into or out of the column, the trial of the warning out of the column and the hero changing height move
 * what the column shows. The browser's anchoring keeps it at the first layout after the change, but not on
 * the hero, which it leaves out, nor where a shorter column clamped its scroll. With the column scrolled, a measure
 * finds the place of the tabs while the shelf showed above the dock, else the hero while its top showed, else the place
 * of the tabs, and puts it back where it showed, the place of the tabs lower by as far as the records moved down in the
 * shelf. The measure of a change of the state finds where they showed before the change: each measure ends by noting
 * how far into the column the place of the tabs and the hero sit, which no scroll changes, and the scroll and where the
 * records sat in the shelf are noted as the state changes, before the pieces draw it, since the change can shorten the
 * column and clamp its scroll first, and show or hide the title row of the shelf. Any other measure starts from where
 * they show now, which the anchoring has kept already, so it puts back only what it moves itself and adds nothing to
 * the anchoring. Then the measure writes --alert-bottom, the lowest bottom of the warning and the two alerts where they
 * lie before the column scrolls, so the open queue leaves the same room under each.
 * The alert of changes not saved lies over the dock, counts in its height, and stays live under the open search.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const ids = [...TOP, "session", "youtube_down", "hero", "shelf", ...PANEL, "unsaved", ...BOTTOM, ...OVER, "window"];
  const places = Object.fromEntries(ids.map((id) => [id, Object.assign(document.createElement("section"), { id })]));
  const pick = (/** @type {string[]} */ wanted) => wanted.map((id) => places[id]);
  const area = (/** @type {string} */ className, /** @type {HTMLElement[]} */ ...inside) => {
    const made = Object.assign(document.createElement("div"), { className });
    made.append(...inside);
    return made;
  };
  const tabs = area("tabs-place");
  const panel = area("side-panel", ...pick(PANEL));
  const glass = area("panel-glass glass-anchored");
  const column = area("column", places.session, places.youtube_down, places.hero, tabs);
  const bottom = area("dock-place", places.unsaved, ...pick(BOTTOM));
  const capsule = area("capsule glass-anchored", ...pick(CAPSULE));
  const wordmark = Object.assign(area("wordmark"), { textContent: "Ritmelli" });
  const top = area("top", wordmark, places.search, area("top-right", capsule, places.shutdown));
  root.append(area("desk", top, column, glass, panel, bottom), ...pick(OVER), places.window);
  refract(glass, "anchored");
  refract(capsule, "anchored");
  new ResizeObserver(() => document.documentElement.style.setProperty("--window-top", `${top.offsetHeight}px`)).observe(top);
  column.addEventListener("scroll", () => column.toggleAttribute("data-scrolled", column.scrollTop > FADE_AFTER));
  /** @type {number | undefined} */
  let noted;
  /** @type {number | undefined} */
  let inside;
  tools.mirror.subscribe(() => {
    noted = column.scrollTop;
    inside = below(records, column) - below(places.shelf, column);
    setTimeout(() => (noted = inside = undefined));
  });
  tabsIn(column, tabs, panel, places, tools);
  const { open: devicesKey, name: devicesName } = devices(places.devices, tools);
  devicesKey.classList.add("sheen");
  devicesName.classList.add("sr");
  const { opener, nextUp } = dock(places.dock, tools);
  effects(places.effects, tools);
  const { text, outgoingCover } = hero(places.hero, tools);
  const measure = (/** @type {string} */ name, /** @type {HTMLElement} */ place) =>
    document.body.style.setProperty(`--${name}-height`, `${place.offsetHeight}px`);
  for (const [name, place] of Object.entries({ dock: bottom, queue: places.queue })) {
    new ResizeObserver(() => measure(name, place)).observe(place);
  }
  mix(places.mix, tools);
  mute(places.mute, tools);
  offline(places.offline, tools);
  pairing(places.pairing, tools);
  queue(places.queue, tools);
  quick(places.quick, tools);
  places.queue.popover = "auto";
  places.queue.className = "glass-floating";
  refract(places.queue, "floating");
  document.addEventListener("ritmelli:open-search", () => places.queue.hidePopover());
  opener.popoverTargetElement = nextUp.popoverTargetElement = places.queue;
  noticeBox.popover = "manual";
  const raise = () => [false, !noticeBox.hidden].forEach((on) => noticeBox.togglePopover(on));
  new MutationObserver(raise).observe(noticeBox, { attributeFilter: ["hidden"], childList: true, subtree: true });
  const edge = getComputedStyle(noticeBox);
  const noticeKey = /** @type {HTMLButtonElement} */ (noticeBox.querySelector("button"));
  noticeKey.popoverTargetAction = "show";
  const key = getComputedStyle(noticeKey);
  const sizes = [key.minHeight, edge.borderTopWidth, edge.borderBottomWidth].map(parseFloat);
  document.body.style.setProperty("--notice-height", `${sizes.reduce((sum, size) => sum + size, 0)}px`);
  places.queue.addEventListener("toggle", () => {
    const open = places.queue.matches(":popover-open");
    opener.setAttribute("aria-expanded", String(open));
    noticeKey.popoverTargetElement = open ? places.queue : null;
    measure("queue", places.queue);
  });
  const { pill } = search(places.search, tools);
  lockSearch(places.search, pill, panel, [...pick(TOP.filter((id) => id !== "search")), column, panel, ...pick(BOTTOM)]);
  session(places.session, tools);
  const { unread, files, records } = shelf(places.shelf, tools);
  const alert = places.youtube_down;
  const alertWithHeroText = () => !alert.hidden && text.checkVisibility();
  column.prepend(unread);
  /** @type {Map<HTMLElement, number>} */
  let depths = new Map();
  const lay = () => {
    const scrolled = noted ?? column.scrollTop;
    const sunk = inside === undefined ? 0 : below(records, column) - below(places.shelf, column) - inside;
    /** @type {(place: HTMLElement) => number} */
    const from = noted === undefined ? (place) => below(place, column) : (place) => (depths.get(place) ?? 0) - scrolled;
    noted = inside = undefined;
    const shelfShows = from(tabs) < below(bottom, column);
    const seen = scrolled ? (shelfShows ? tabs : (from(places.hero) >= 0 ? places.hero : tabs)) : undefined;
    const was = seen ? from(seen) : 0;
    const taken = alertWithHeroText() || !places.session.hidden;
    unread.toggleAttribute("data-over-hero", !taken);
    const over = !taken && getComputedStyle(unread).position === "absolute" && files.scrollHeight <= files.clientHeight;
    unread.toggleAttribute("data-over-hero", over);
    places.hero.toggleAttribute("data-alert", over && !unread.hidden);
    if (seen) column.scrollTop += below(seen, column) - was + (seen === tabs ? sunk : 0);
    depths = new Map([tabs, places.hero].map((place) => [place, below(place, column) + column.scrollTop]));
    root.style.setProperty("--alert-bottom", `${Math.max(...[alert, unread, places.session].map((place) => place.offsetTop + place.offsetHeight))}px`);
  };
  const resized = new ResizeObserver(lay);
  for (const each of [unread, places.hero, alert]) resized.observe(each);
  document.fonts.addEventListener("loadingdone", lay);
  shutdown(places.shutdown, tools);
  unsaved(places.unsaved, tools);
  welcome(places.welcome, tools);
  usage(places.usage, tools);
  offer(places.offer, tools);
  windowControls(places.window, tools);
  youtubeDown(places.youtube_down, tools);
  const layAlert = () => {
    const withText = alertWithHeroText();
    const lifted = SHORT.matches && !COMPACT.matches && ![places.unsaved, unread, places.session].every((place) => place.hidden);
    alert.toggleAttribute("data-over", withText && !COMPACT.matches && !lifted);
    places.hero.toggleAttribute("data-room", withText && !lifted);
    const at = { top: text.offsetTop, left: text.offsetLeft, width: text.offsetWidth };
    for (const [name, size] of Object.entries(at)) root.style.setProperty(`--alert-${name}`, `${size}px`);
    places.hero.style.setProperty("--hero-room", `${alert.offsetHeight}px`);
    places.hero.style.setProperty("--live-short", "0px");
    places.hero.removeAttribute("data-short");
    const room = bottom.getBoundingClientRect().top - column.getBoundingClientRect().top - places.hero.offsetTop;
    const short = () => Math.max(0, places.hero.getBoundingClientRect().height - room);
    places.hero.toggleAttribute("data-short", short() > (places.hero.hasAttribute("data-live") ? outgoingCover.offsetWidth : 0));
    places.hero.style.setProperty("--live-short", `${short()}px`);
    lay();
  };
  const placed = new ResizeObserver(layAlert);
  for (const each of [places.session, alert, places.hero, partOf(text, ".hero-text"), column, bottom]) placed.observe(each);
  const shown = new MutationObserver((changes) => changes.some(({ target, oldValue }) => (oldValue === null) === /** @type {HTMLElement} */ (target).hidden) && layAlert());
  for (const each of [places.session, places.hero, alert]) shown.observe(each, { subtree: true, attributeFilter: ["hidden"], attributeOldValue: true });
  pressUnderFinger(root, PRESSABLE);
}
