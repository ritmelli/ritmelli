import { notice, noticeDone } from "../notice.js";
import { popBack, pushBack } from "../pieces/back.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { mount as miniHeader } from "../pieces/mini_header/piece.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as nextLine } from "../pieces/next_line/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { onEscape } from "../pieces/overlay.js";
import { mount as player } from "../pieces/player/piece.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { encase } from "../pieces/queue/case.js";
import { mount as queue } from "../pieces/queue/piece.js";
import { mount as search } from "../pieces/search/piece.js";
import { mount as shelf } from "../pieces/shelf/piece.js";

/** @import { Tools } from "../main.js" */

/** @type {Record<string, string[]>} */
const PANES = {
  player: ["player", "next_line", "mix"], effects: ["effects", "devices"], queue: ["queue"], shelf: ["search", "shelf"],
};
const PLACES = [...Object.values(PANES).flat(), "bar", "offline"];

const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("phone.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/**
 * Lays the phone out as the player and three panes over a button row that never moves: Mute voice, then Effects, Queue
 * and Shelf, each of which opens its pane in place of the player, and brings the player back when it is lit. The mini
 * header on top of a pane, Esc and the back button of Android bring the player back too. The panes share one entry of
 * history, so going from one pane to another and then back shows the player, and the next back leaves the page. Each
 * pane comes back scrolled where it was left. The dial of the voice effect on the receiver opens Effects before the
 * receiver scrolls to the effect in use, so it still takes the person there, as it did on the stage. The next line of
 * the player opens Queue, which shows what it tells.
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
  panes.player.prepend(Object.assign(document.createElement("p"), { className: "brand", textContent: "Ritmelli" }));
  let shown = "player";
  /** @type {Record<string, number>} */
  const scrolled = {};
  const row = Object.assign(document.createElement("div"), { id: "buttons" });
  const mute = Object.assign(document.createElement("button"), { className: "mute", type: "button" });
  const opens = Object.keys(PANES).filter((name) => name !== "player").map((name) => {
    const open = Object.assign(document.createElement("button"), { type: "button", textContent: tools.t(`phone.${name}`) });
    open.dataset.pane = name;
    open.setAttribute("aria-pressed", "false");
    open.addEventListener("click", () => show(shown === name ? "player" : name));
    panes[name].tabIndex = -1;
    panes[name].setAttribute("aria-label", open.textContent);
    return open;
  });
  row.append(mute, ...opens);
  root.append(places.bar, ...Object.values(panes), row, places.offline);
  document.body.dataset.pane = shown;
  miniHeader(places.bar, tools);
  devices(places.devices, tools);
  effects(places.effects, tools);
  mix(places.mix, tools);
  nextLine(places.next_line, tools);
  offline(places.offline, tools);
  player(places.player, tools);
  queue(places.queue, tools);
  encase(places.queue, tools);
  search(places.search, tools);
  shelf(places.shelf, tools);
  pressUnderFinger(places.devices, "#devices > button");
  pressUnderFinger(root, PRESSABLE);
  pressUnderFinger(row, "button");

  /**
   * Shows one pane, names it in the data-pane of the body and in a ritmelli:pane event on the document, for the pieces
   * that change with it. The focus goes to a pane that opens, and back to its button when the player comes back.
   * Leaving a pane also takes the entry of the search results, which stay as they are, so a back on another pane
   * brings the player back and does not close results out of sight.
   * @param {string} name
   */
  function show(name) {
    const from = shown;
    scrolled[from] = panes[from].scrollTop;
    popBack("search");
    if (name === "player") popBack("pane");
    if (from === "player") pushBack("pane", () => show("player"));
    shown = name;
    for (const [each, pane] of Object.entries(panes)) pane.hidden = each !== name;
    panes[name].scrollTop = scrolled[name] ?? 0;
    document.body.dataset.pane = name;
    document.dispatchEvent(new CustomEvent("ritmelli:pane", { detail: name }));
    for (const open of opens) open.setAttribute("aria-pressed", String(open.dataset.pane === name));
    const left = /** @type {HTMLElement} */ (opens.find((open) => open.dataset.pane === from));
    (name === "player" ? left : panes[name]).focus({ preventScroll: true });
  }
  /** @type {HTMLElement} */ (places.bar.querySelector(".open")).addEventListener("click", () => show("player"));
  places.next_line.addEventListener("click", () => show("queue"));
  places.mix.addEventListener("click", (event) => {
    if (event.target instanceof Element && event.target.closest(".effect")) show("effects");
  }, true);
  onEscape("pane", () => shown !== "player", () => show("player"));

  function drawMute() {
    const muted = String(Boolean(tools.mirror.state.voice?.muted));
    if (mute.getAttribute("aria-pressed") === muted) return;
    mute.setAttribute("aria-pressed", muted);
    mute.textContent = tools.t(muted === "true" ? "phone.muted" : "phone.mute");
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
