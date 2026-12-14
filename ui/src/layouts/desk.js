import { notice, noticeDone } from "../notice.js";
import { mount as deck } from "../pieces/deck/piece.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { mount as hero } from "../pieces/hero/piece.js";
import { icon } from "../pieces/icons.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as nextDeck } from "../pieces/next_deck/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { mount as pairing } from "../pieces/pairing/piece.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { mount as queue } from "../pieces/queue/piece.js";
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
 * The Mute voice key, under the mixer in the side panel.
 * @param {HTMLElement} place
 * @param {Tools} tools
 */
function muteVoice(place, { send, mirror, t }) {
  const button = Object.assign(document.createElement("button"), { type: "button" });
  const label = document.createElement("span");
  place.append(button);
  function draw() {
    const muted = Boolean(mirror.state.voice?.muted);
    const text = t(muted ? "top.muted" : "bar.mute");
    if (button.getAttribute("aria-pressed") !== String(muted)) {
      button.innerHTML = icon(muted ? "mic-off" : "mic");
      button.append(label);
    }
    button.setAttribute("aria-pressed", String(muted));
    button.title = t(muted ? "top.muted_click" : "bar.mute");
    if (label.textContent !== text) label.textContent = text;
  }
  button.addEventListener("click", async () => {
    const on = !mirror.state.voice?.muted;
    const reply = await send("mute", { on });
    if (!reply.ok) notice(reply.error);
    else noticeDone(t(on ? "bar.muted_notice" : "bar.back_notice"));
  });
  mirror.subscribe(draw);
  draw();
}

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
 * The desk in two columns under its top: the left one holds the warning of a file of the shelf that did not open, the
 * hero, the deck with its visor, the place of the tabs and the shelf, with the place of the dock under it, and the side
 * panel holds the mixer, Mute voice, the effects and the queue. While that warning shows at the top of the column, the
 * lid of the deck gives up the height of the warning and the gap under it, as it does for the error of the deck; while
 * the hero shows a track, the warning lies over the hero, which makes room for it, and the lid gives up nothing.
 * Below 1000 px the desk is one column, and the pieces of the side panel move to the place of the tabs, keeping their
 * focus and an open dialog. The height of the hero goes to --hero-height, which the lid of the deck leaves.
 * The window controls come last, after the overlays.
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
  const column = area("column", area("hero-place", ...pick(HERO)), tabs, places.shelf);
  const dock = area("dock-place");
  const desk = area("desk", area("top", ...pick(TOP)), column, panel, dock);
  root.append(desk, ...pick(OVER), places.window);
  deck(places.deck, tools);
  devices(places.devices, tools);
  effects(places.effects, tools);
  hero(places.hero, tools);
  new ResizeObserver(() => root.style.setProperty("--hero-height", `${places.hero.offsetHeight}px`)).observe(places.hero);
  mix(places.mix, tools);
  muteVoice(places.mute, tools);
  nextDeck(places.next_deck, tools);
  offline(places.offline, tools);
  pairing(places.pairing, tools);
  queue(places.queue, tools);
  search(places.search, tools);
  lockSearch(places.search, panel, [...pick(TOP.filter((id) => id !== "search")), column, panel, dock]);
  shelf(places.shelf, tools);
  const unread = /** @type {HTMLElement} */ (places.shelf.querySelector("#shelf-unread"));
  column.prepend(unread);
  const room = new ResizeObserver(() => {
    const height = unread.offsetHeight;
    const above = height && getComputedStyle(unread).position !== "absolute";
    desk.style.setProperty("--unread-height", `${height}px`);
    desk.style.setProperty("--unread-room", `${above ? height + parseFloat(getComputedStyle(column).rowGap) : 0}px`);
  });
  room.observe(unread);
  room.observe(places.hero);
  shutdown(places.shutdown, tools);
  welcome(places.welcome, tools);
  usage(places.usage, tools);
  visor(places.visor, tools);
  windowControls(places.window, tools);
  const move = () => {
    const place = COMPACT.matches ? tabs : panel;
    for (const piece of pick(PANEL)) place.moveBefore(piece, null);
  };
  COMPACT.addEventListener("change", move);
  move();
  pressUnderFinger(root, PRESSABLE);
}
