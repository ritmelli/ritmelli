import { notice, noticeDone } from "../notice.js";
import { popBack, pushBack } from "../pieces/back.js";
import { mount as bar } from "../pieces/bar/piece.js";
import { mount as deck } from "../pieces/deck/piece.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { encase } from "../pieces/queue/case.js";
import { mount as queue } from "../pieces/queue/piece.js";
import { mount as search } from "../pieces/search/piece.js";
import { mount as shelf } from "../pieces/shelf/piece.js";

/** @import { Tools } from "../main.js" */

const PAGE = ["devices", "search", "shelf", "queue"];
const STAGE = ["deck", "mix", "effects"];
const PLACES = [...PAGE, "stage", ...STAGE, "bar", "offline"];
const DOWN = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"
stroke-linejoin="round" aria-hidden="true"><path d="M5.5 9l6.5 6.5L18.5 9"/></svg>`;
const MIC = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"
aria-hidden="true"><rect x="9" y="3" width="6" height="11" rx="3"/>
<path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/><path class="slash" d="M4 4l16 16" stroke-width="2.2"/></svg>`;

const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("phone.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const places = Object.fromEntries(PLACES.map((id) => [id, Object.assign(document.createElement("section"), { id })]));
  const page = PAGE.map((id) => places[id]);
  const strip = places.bar;
  const stage = Object.assign(places.stage, { tabIndex: -1 });
  stage.setAttribute("role", "dialog");
  stage.setAttribute("aria-label", tools.t("stage.label"));
  const close = Object.assign(document.createElement("button"), { className: "close", type: "button", innerHTML: DOWN });
  close.title = tools.t("stage.close");
  const mute = Object.assign(document.createElement("button"), { className: "mute", type: "button", innerHTML: MIC });
  mute.setAttribute("aria-label", tools.t("bar.mute"));
  const head = document.createElement("header");
  head.append(close);
  head.append(mute);
  const rows = STAGE.map((id) => places[id]);
  const inside = [head, ...rows];
  for (const each of inside) each.inert = true;
  stage.append(...inside);
  root.append(...page, stage, strip, places.offline);
  bar(places.bar, tools);
  deck(places.deck, tools);
  devices(places.devices, tools);
  effects(places.effects, tools);
  mix(places.mix, tools);
  offline(places.offline, tools);
  queue(places.queue, tools);
  encase(places.queue, tools);
  search(places.search, tools);
  shelf(places.shelf, tools);
  pressUnderFinger(places.devices, "#devices > button");
  pressUnderFinger(root, PRESSABLE);
  const open = /** @type {HTMLElement} */ (strip.querySelector(".open"));
  open.setAttribute("aria-controls", stage.id);
  open.setAttribute("aria-expanded", "false");

  /** @param {boolean} on */
  function show(on) {
    stage.toggleAttribute("data-open", on);
    for (const each of [...page, strip]) each.inert = on;
    for (const each of inside) each.inert = !on;
    open.setAttribute("aria-expanded", String(on));
    (on ? stage : open).focus({ preventScroll: true });
  }
  function shut() {
    if (!stage.hasAttribute("data-open")) return;
    show(false);
    popBack("stage");
  }
  function raise() {
    stage.scrollTop = 0;
    pushBack("stage", () => show(false));
    show(true);
  }
  open.addEventListener("click", raise);
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !stage.hasAttribute("data-open")) return;
    event.preventDefault();
    event.stopPropagation();
    shut();
  }, true);
  close.addEventListener("click", shut);

  function drawMute() {
    const muted = Boolean(tools.mirror.state.voice?.muted);
    mute.setAttribute("aria-pressed", String(muted));
    mute.title = tools.t(muted ? "bar.muted_tap" : "bar.mute");
  }
  mute.addEventListener("click", async () => {
    const on = !tools.mirror.state.voice?.muted;
    const reply = await tools.send("mute", { on });
    if (!reply.ok) notice(reply.error);
    else noticeDone(tools.t(on ? "bar.muted_notice" : "bar.back_notice"));
  });
  pressUnderFinger(head, ".mute");
  tools.mirror.subscribe(drawMute);
  drawMute();
}
