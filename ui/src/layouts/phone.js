import { notice, noticeDone } from "../notice.js";
import { popBack, pushBack } from "../pieces/back.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { icon } from "../pieces/icons.js";
import { videoIn } from "../pieces/link.js";
import { mount as miniHeader } from "../pieces/mini_header/piece.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as nextLine } from "../pieces/next_line/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { onEscape } from "../pieces/overlay.js";
import { mount as player } from "../pieces/player/piece.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { mount as queue, playsRow } from "../pieces/queue/piece.js";
import { mount as quick } from "../pieces/quick/piece.js";
import { refract } from "../pieces/refraction.js";
import { cancels, mount as search, playsLine } from "../pieces/search/piece.js";
import { mount as session } from "../pieces/session/piece.js";
import { mount as shelf, playsRecord } from "../pieces/shelf/piece.js";
import { mount as unsaved } from "../pieces/unsaved/piece.js";
import { mount as visor } from "../pieces/visor/piece.js";

/** @import { Tools } from "../main.js" */

/** @type {Record<string, string[]>} */
const PANES = {
  player: ["player", "next_line", "mix", "quick"], effects: ["effects", "devices"], queue: ["queue"], shelf: ["search", "shelf"],
  search: [],
};
const PLACES = [...Object.values(PANES).flat(), "mini_header", "offline", "session", "unsaved", "visor"];
/** @type {Record<string, Parameters<typeof icon>[0]>} */
const ICONS = { effects: "waves-filled", queue: "queue-filled", shelf: "layers-filled" };
const YOUTUBE = /^https?:\/\/(?:www\.)?(?:youtube\.com|youtu\.be)\//;
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("phone.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/**
 * Lays the phone out as the player and the panes that open in its place: those of a button row that never moves, with
 * Mute voice, then Effects, Queue and Shelf, each of which opens its pane and brings the player back when it is lit;
 * and the search, which the magnifier at the top of the player opens in a pane of its own, with no mini header and no
 * button row. The mini header on top of a pane, Esc and the back button of Android bring the player back too. The panes
 * share one entry of history, so going from one pane to another and then back shows the player, and the next back
 * leaves the page. Each pane comes back scrolled where it was left, and the Shelf at its top once the results of the
 * search that it showed have left. A tap on the row, the mini header or the next line,
 * or Esc, changes the pane in the hero morph: the cover of the player and the one of the mini header pass into each
 * other while the rest of the page crosses over, unless the person asked for reduced motion. The back button changes it
 * at once, as a browser may already move the page on its own back, as Safari does on a swipe, and so do the magnifier,
 * Cancel, a song played from the search, a record played from the grid of the Shelf and a track played from the Queue,
 * whose other keys leave the Queue open. The next line of the player
 * opens Queue, which shows what it tells. Cancel, Esc and back in the pane of the search bring the player back and
 * empty the search, and so does a song played from the search, in this pane or on the Shelf. On the Shelf, a long press
 * on a record opens its menu and leaves the Shelf open, and the Cancel of the search empties it and takes the focus to
 * the Shelf, which puts the keyboard of the phone away.
 * Paste a YouTube link takes a link of YouTube from the clipboard where the browser lets the page read it; over the
 * http of the home network, where it does not, it tells the person to paste in the field. The visor of the transition
 * sits in the player, under the two covers it shows while two tracks cross. The alert of changes not saved and the one
 * of a session sit over the mini header and every pane, which give them their room, so they stay in view on each of
 * them. The top of the player goes to --player-top, for the notice, which sits below the magnifier there.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const places = Object.fromEntries(PLACES.map((id) => [id, Object.assign(document.createElement("section"), { id })]));
  /** @type {Record<string, HTMLElement>} */
  const panes = {};
  for (const [name, inside] of Object.entries(PANES)) {
    const pane = Object.assign(document.createElement("section"), {
      id: `pane-${name}`, className: "pane", hidden: name !== "player",
    });
    pane.append(...inside.map((id) => places[id]));
    panes[name] = pane;
  }
  const openSearch = Object.assign(document.createElement("button"), {
    type: "button", className: "open-search", innerHTML: icon("search"),
  });
  openSearch.setAttribute("aria-label", tools.t("phone.search"));
  refract(openSearch, "circle");
  const head = document.createElement("header");
  head.append(Object.assign(document.createElement("p"), { className: "brand", textContent: "Ritmelli" }), openSearch);
  panes.player.prepend(head);
  const paste = Object.assign(document.createElement("button"), {
    type: "button", className: "paste", innerHTML: icon("link"),
  });
  paste.append(tools.t("phone.paste_link"));
  const hint = Object.assign(document.createElement("p"), { className: "hint" });
  hint.setAttribute("role", "status");
  panes.search.setAttribute("aria-label", tools.t("phone.search"));
  panes.search.append(paste, hint);
  let shown = "player";
  /** @type {Record<string, number>} */
  const scrolled = {};
  const row = Object.assign(document.createElement("div"), { id: "buttons" });
  const mute = Object.assign(rowButton(), { className: "mute" });
  const opens = Object.keys(ICONS).map((name) => {
    const open = rowButton();
    draw(open, ICONS[name], tools.t(`phone.${name}`));
    open.dataset.pane = name;
    open.setAttribute("aria-pressed", "false");
    open.addEventListener("click", () => morph(shown === name ? "player" : name));
    panes[name].tabIndex = -1;
    panes[name].setAttribute("aria-label", open.textContent);
    return open;
  });
  row.append(mute, ...opens);
  root.append(places.unsaved, places.session, places.mini_header, ...Object.values(panes), row, places.offline);
  document.body.dataset.pane = shown;
  const { open: openPlayer } = miniHeader(places.mini_header, tools);
  const { open: devicesKey } = devices(places.devices, tools);
  effects(places.effects, tools);
  mix(places.mix, tools);
  nextLine(places.next_line, tools);
  offline(places.offline, tools);
  const { crossing } = player(places.player, tools);
  queue(places.queue, tools);
  quick(places.quick, tools);
  const { field, found } = search(places.search, tools);
  session(places.session, tools);
  shelf(places.shelf, tools);
  unsaved(places.unsaved, tools);
  new ResizeObserver(() => document.body.style.setProperty("--player-top", `${panes.player.offsetTop}px`)).observe(panes.player);
  crossing.append(places.visor);
  visor(places.visor, tools);
  pressUnderFinger(places.devices, "button", false, (key) => key === devicesKey);
  pressUnderFinger(root, PRESSABLE);
  pressUnderFinger(row, "button");

  /**
   * Shows one pane, names it in the data-pane of the body and in a ritmelli:pane event on the document, for the pieces
   * that change with it. The search sits in the pane of the magnifier while it is open, and on the Shelf otherwise. The
   * focus goes to a pane that opens, or to the field of the search in the pane of the magnifier, and back to the button
   * of that pane in the row, or to the magnifier for its own pane, when the player comes back. Leaving a pane also
   * takes the entry of the search results, which stay as they are, so a back on another pane brings the player back and
   * does not close results out of sight.
   * The pane already shown changes nothing: a morph shows its pane only once the browser has taken the page, a second
   * tap or Esc in between asks for that pane again, and the player shown twice would hold one more entry of history,
   * which each back would then put back.
   * @param {string} name
   */
  function show(name) {
    if (name === shown) return;
    const from = shown;
    scrolled[from] = panes[from].scrollTop;
    popBack("search");
    if (name === "player") popBack("pane");
    if (from === "player") pushBack("pane", () => show("player"));
    shown = name;
    const home = name === "search" ? panes.search : panes.shelf;
    // The magnifier takes the results left on the Shelf, and the place kept there was among them.
    if (name === "search" && !found.hidden) scrolled.shelf = 0;
    if (places.search.parentElement !== home) home.prepend(places.search);
    hint.textContent = "";
    for (const [each, pane] of Object.entries(panes)) pane.hidden = each !== name;
    panes[name].scrollTop = scrolled[name] ?? 0;
    document.body.dataset.pane = name;
    document.dispatchEvent(new CustomEvent("ritmelli:pane", { detail: name }));
    for (const open of opens) open.setAttribute("aria-pressed", String(open.dataset.pane === name));
    const left = from === "search" ? openSearch : opens.find((open) => open.dataset.pane === from);
    const focused = name === "player" ? left : name === "search" ? field : panes[name];
    /** @type {HTMLElement} */ (focused).focus({ preventScroll: true });
  }
  openSearch.addEventListener("click", () => show("search"));
  places.search.addEventListener("click", (event) => {
    const cancel = cancels(event.target);
    if (playsLine(event.target) || (cancel && shown === "search")) show("player");
    else if (cancel) panes.shelf.focus({ preventScroll: true });
  });
  places.shelf.addEventListener("click", (event) => {
    if (playsRecord(event.target)) show("player");
  });
  places.queue.addEventListener("click", (event) => {
    if (playsRow(event.target)) show("player");
  });
  paste.addEventListener("click", async () => {
    field.focus();
    field.select();
    const link = await navigator.clipboard?.readText?.().catch(() => null);
    if (typeof link !== "string") hint.textContent = tools.t("phone.paste_hint");
    else if (YOUTUBE.test(link) || videoIn(link)) {
      field.value = videoIn(link) ? link.replace(/\s+/g, " ") : link;
      field.dispatchEvent(new Event("input"));
    }
  });
  field.addEventListener("input", () => {
    hint.textContent = "";
  });

  /**
   * Shows one pane in a view transition of the browser, the hero morph, when the browser has them and the person did
   * not ask for reduced motion; else at once.
   * @param {string} name
   */
  function morph(name) {
    if (reducedMotion.matches || !("startViewTransition" in document)) show(name);
    else document.startViewTransition(() => show(name));
  }
  openPlayer.addEventListener("click", () => morph("player"));
  places.next_line.addEventListener("click", () => morph("queue"));
  onEscape("pane", () => shown !== "player", () => morph("player"));

  function drawMute() {
    const muted = String(Boolean(tools.mirror.state.voice?.muted));
    if (mute.getAttribute("aria-pressed") === muted) return;
    mute.setAttribute("aria-pressed", muted);
    const on = muted === "true";
    draw(mute, on ? "mic-off" : "mic-filled", tools.t(on ? "phone.muted" : "phone.mute"));
  }
  mute.addEventListener("click", async () => {
    const on = !tools.mirror.state.voice?.muted;
    const reply = await tools.send("mute", { on });
    if (!reply.ok) notice(reply.error);
    else noticeDone(tools.t(on ? "phone.muted_notice" : "phone.back_notice"));
  });
  tools.mirror.subscribe(drawMute);
  drawMute();
}

/** A button of the button row: a circle of glass that holds its icon, and its name under it. */
function rowButton() {
  const circle = Object.assign(document.createElement("span"), { className: "circle" });
  const button = Object.assign(document.createElement("button"), { type: "button" });
  button.append(circle, document.createElement("span"));
  refract(circle, "circle");
  return button;
}

/**
 * Draws the icon of a button of the button row in its circle, and its name under it.
 * @param {HTMLButtonElement} button
 * @param {Parameters<typeof icon>[0]} drawing
 * @param {string} name
 */
function draw(button, drawing, name) {
  const circle = /** @type {HTMLElement} */ (button.firstElementChild);
  circle.querySelector("svg")?.remove();
  circle.insertAdjacentHTML("beforeend", icon(drawing));
  /** @type {HTMLElement} */ (button.lastElementChild).textContent = name;
}
