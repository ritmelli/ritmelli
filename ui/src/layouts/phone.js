import { notice, noticeDone } from "../notice.js";
import { popBack, pushBack } from "../pieces/back.js";
import { mount as bar } from "../pieces/bar/piece.js";
import { mount as deck } from "../pieces/deck/piece.js";
import { mount as devices } from "../pieces/devices/piece.js";
import { mount as effects } from "../pieces/effects/piece.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { onEscape } from "../pieces/overlay.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { encase } from "../pieces/queue/case.js";
import { mount as queue } from "../pieces/queue/piece.js";
import { mount as search } from "../pieces/search/piece.js";
import { mount as shelf } from "../pieces/shelf/piece.js";
import { cables } from "../pixel/sheets/cables.js";

/** @import { Tools } from "../main.js" */

const PAGE = ["devices", "search", "shelf", "queue"];
const STAGE = ["deck", "mix", "effects"];
const PLACES = [...PAGE, "stage", ...STAGE, "bar", "offline"];
const SURE_PX = 6;
const PULL_PX = 160;
const PULL_SHARE = 0.22;
const LIFT_SHARE = 0.2;
const LANDED_MS = 450;
const FLICK_PX = 40;
const FLICK_PX_PER_MS = 0.5;
const DOWN = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"
stroke-linejoin="round" aria-hidden="true"><path d="M5.5 9l6.5 6.5L18.5 9"/></svg>`;
const PLATE = `<p class="title" aria-hidden="true">
<span class="plate"><span class="lamp"></span><span class="brand">RITMELLI</span></span></p>`;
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
 * @param {HTMLElement} stage
 * @param {() => void} shut
 * @param {() => void} land
 * @param {() => void} moved
 */
function pulled(stage, shut, land, moved) {
  /** @type {{id: number, x: number, y: number, last: number, at: number, speed: number} | null} */
  let pull = null;
  const settle = () => {
    pull = null;
    stage.removeAttribute("data-pulling");
    stage.style.transform = "";
  };
  stage.addEventListener("pointerdown", (event) => {
    const from = /** @type {Element} */ (event.target);
    if (event.pointerType !== "touch" || stage.scrollTop > 0 || stage.hasAttribute("data-pulling") || from.closest("input[type=range]")) return;
    pull = { id: event.pointerId, x: event.clientX, y: event.clientY, last: event.clientY, at: event.timeStamp, speed: 0 };
  });
  stage.addEventListener("pointermove", (event) => {
    if (!pull || event.pointerId !== pull.id) return;
    const down = event.clientY - pull.y;
    const aside = Math.abs(event.clientX - pull.x);
    if (!stage.hasAttribute("data-pulling")) {
      if (Math.hypot(down, aside) < SURE_PX) return;
      if (down <= aside) return settle();
      land();
      stage.toggleAttribute("data-pulling", true);
    }
    if (event.timeStamp > pull.at) pull.speed = (event.clientY - pull.last) / (event.timeStamp - pull.at);
    pull.last = event.clientY;
    pull.at = event.timeStamp;
    stage.style.transform = `translateY(${Math.max(0, down)}px)`;
    moved();
  });
  stage.addEventListener("pointerup", (event) => {
    if (!pull || event.pointerId !== pull.id) return;
    const down = event.clientY - pull.y;
    const far = down > Math.min(PULL_PX, innerHeight * PULL_SHARE) || (down > FLICK_PX && pull.speed > FLICK_PX_PER_MS);
    settle();
    if (far) shut();
  });
  stage.addEventListener("pointercancel", () => {
    settle();
    moved();
  });
  /** @param {TouchEvent} event */
  const swallow = (event) => {
    if (stage.hasAttribute("data-pulling") && event.cancelable) event.preventDefault();
  };
  const top = () => {
    const at = stage.scrollTop <= 0;
    stage.toggleAttribute("data-top", at);
    if (at) stage.addEventListener("touchmove", swallow, { passive: false });
    else stage.removeEventListener("touchmove", swallow);
  };
  stage.addEventListener("scroll", top, { passive: true });
  top();
}

/**
 * @param {HTMLElement} strip
 * @param {HTMLElement} stage
 * @param {HTMLElement} head
 * @param {() => void} raise
 * @param {() => void} moved
 */
function lifted(strip, stage, head, raise, moved) {
  /** @type {{id: number, x: number, y: number, up: number, last: number, at: number, speed: number} | null} */
  let lift = null;
  let landing = 0;
  const heads = /** @type {HTMLElement[]} */ ([...head.children]);
  const reach = () => stage.offsetHeight - strip.offsetHeight;
  /** @param {number} y */
  const carry = (y) => {
    const span = reach();
    const shown = (3 * y) / span - 2;
    strip.style.transform = `translateY(${y - span}px)`;
    strip.style.opacity = String(shown);
    for (const each of heads) each.style.opacity = String(1 - 2 * shown);
  };
  const rest = () => {
    clearTimeout(landing);
    stage.removeAttribute("data-lifting");
    stage.style.removeProperty("transform");
    for (const each of [strip, ...heads]) each.style.removeProperty("opacity");
    strip.style.removeProperty("transform");
    moved();
  };
  strip.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "touch" || stage.hasAttribute("data-pulling")) return;
    lift = { id: event.pointerId, x: event.clientX, y: event.clientY, up: 0, last: event.clientY, at: event.timeStamp, speed: 0 };
  });
  strip.addEventListener("pointermove", (event) => {
    if (!lift || event.pointerId !== lift.id) return;
    const up = lift.y - event.clientY;
    const aside = Math.abs(event.clientX - lift.x);
    if (!stage.hasAttribute("data-pulling")) {
      if (Math.hypot(up, aside) < SURE_PX) return;
      if (aside > up) {
        lift = null;
        return;
      }
      clearTimeout(landing);
      stage.scrollTop = 0;
      stage.toggleAttribute("data-pulling", true);
      stage.toggleAttribute("data-lifting", true);
    }
    if (event.timeStamp > lift.at) lift.speed = (lift.last - event.clientY) / (event.timeStamp - lift.at);
    lift.last = event.clientY;
    lift.at = event.timeStamp;
    lift.up = up;
    const span = reach();
    const y = Math.min(Math.max(span - up, 0), span);
    stage.style.transform = `translateY(${y}px)`;
    carry(y);
    moved();
  });
  /** @param {PointerEvent} event */
  const drop = (event) => {
    if (!lift || event.pointerId !== lift.id) return;
    const far = lift.up > innerHeight * LIFT_SHARE || lift.speed > FLICK_PX_PER_MS;
    lift = null;
    if (!stage.hasAttribute("data-pulling")) return;
    if (far) raise();
    stage.removeAttribute("data-pulling");
    stage.style.transform = far ? "" : `translateY(${reach()}px)`;
    carry(far ? 0 : reach());
    moved();
    landing = setTimeout(rest, LANDED_MS);
  };
  strip.addEventListener("pointerup", drop);
  strip.addEventListener("pointercancel", drop);
  strip.addEventListener("touchmove", (event) => {
    if (stage.hasAttribute("data-pulling") && event.cancelable) event.preventDefault();
  }, { passive: false });
  return rest;
}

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
  head.insertAdjacentHTML("beforeend", PLATE);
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
  cables(stage, places.deck, places.mix, places.effects);
  const open = /** @type {HTMLElement} */ (strip.querySelector(".open"));
  open.setAttribute("aria-controls", stage.id);
  open.setAttribute("aria-expanded", "false");

  let haloFrame = 0;
  const syncHalo = () => {
    const shown = getComputedStyle(stage).visibility === "visible";
    const lifting = stage.hasAttribute("data-lifting");
    stage.toggleAttribute("data-halo", shown && (lifting || stage.getBoundingClientRect().top <= strip.getBoundingClientRect().top));
    if (!haloFrame && stage.getAnimations().length) haloFrame = requestAnimationFrame(stepHalo);
  };
  const stepHalo = () => {
    haloFrame = 0;
    syncHalo();
  };

  /** @param {boolean} on */
  function show(on) {
    if (!stage.hasAttribute("data-pulling")) land();
    stage.toggleAttribute("data-open", on);
    for (const each of [...page, strip]) each.inert = on;
    for (const each of inside) each.inert = !on;
    open.setAttribute("aria-expanded", String(on));
    (on ? stage : open).focus({ preventScroll: true });
    syncHalo();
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
  onEscape("stage", () => stage.hasAttribute("data-open"), shut);
  close.addEventListener("click", shut);
  const land = lifted(strip, stage, head, raise, syncHalo);
  pulled(stage, shut, land, syncHalo);
  const last = rows[rows.length - 1];
  const wall = new ResizeObserver(() => {
    const end = last.offsetTop + last.offsetHeight + parseFloat(getComputedStyle(stage).paddingBottom);
    stage.style.setProperty("--content-height", `${end}px`);
  });
  for (const each of rows) wall.observe(each);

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
