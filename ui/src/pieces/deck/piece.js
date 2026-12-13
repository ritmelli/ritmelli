import { notice } from "../../notice.js";
import { scale } from "../../pixel/engine.js";
import { dress } from "../../pixel/sheets/deck.js";
import { said } from "../../texts.js";
import { pressUnderFinger } from "../press.js";
import { paintSave, pressSave, saveButton, showsSave, videoOf, videoOn } from "../save/button.js";
import { bpmText, speedText, tempoOf } from "../tempo.js";
import { clock, position, since, speedAt } from "./air.js";
import { seekBar } from "./seek.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const MARQUEE_PX_S = 36;
const MARQUEE_PAUSE_S = 2;
const UNTYPED = ["range", "checkbox", "radio", "button", "submit"];
const ACTIONS = {
  idle: "deck.play", loading: "deck.pause", playing: "deck.pause", paused: "deck.resume", ended: "deck.play_again",
};
const MARKUP = `<p class="status"></p>
<h2 class="title"><span class="marquee"></span></h2>
<p class="channel"><span></span></p>
<p class="tempo" hidden><span class="unit"></span> <b></b> <span class="speed"></span></p>
<div class="time">
<span class="elapsed">0:00</span>
<input class="bar" type="range" min="0" max="0" step="any" value="0">
<span class="length">0:00</span>
</div>
<div class="buttons">
<button class="shuffle" type="button" aria-pressed="false"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 17h2.6c1.7 0 2.8-.7 3.8-2.1l4.2-5.8C14.6 7.7 15.7 7 17.4 7H21"/><path d="M3 7h2.6c1.7 0 2.8.7 3.8 2.1l.5.7M14.1 14.2l.5.7c1 1.4 2.1 2.1 3.8 2.1H21"/><path d="M18.5 4.5L21 7l-2.5 2.5M18.5 14.5L21 17l-2.5 2.5"/></svg></button>
<button class="previous" type="button"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="5" y="5.5" width="2.4" height="13" rx="1" fill="currentColor"/><path d="M19 6.3v11.4a.9.9 0 0 1-1.4.73l-8-5.7a.9.9 0 0 1 0-1.46l8-5.7a.9.9 0 0 1 1.4.73z" fill="currentColor"/></svg></button>
<button class="toggle" type="button"><svg class="play" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l12.5-7.5z" fill="currentColor"/></svg><svg class="pause" viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="5" width="4.2" height="14" rx="1" fill="currentColor"/><rect x="13.8" y="5" width="4.2" height="14" rx="1" fill="currentColor"/></svg></button>
<button class="next" type="button"><svg viewBox="0 0 24 24" aria-hidden="true"><rect x="16.6" y="5.5" width="2.4" height="13" rx="1" fill="currentColor"/><path d="M5 6.3v11.4a.9.9 0 0 0 1.4.73l8-5.7a.9.9 0 0 0 0-1.46l-8-5.7A.9.9 0 0 0 5 6.3z" fill="currentColor"/></svg></button>
<button class="repeat" type="button" aria-pressed="false"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M4 12V9.8A3.3 3.3 0 0 1 7.3 6.5H19.5"/><path d="M17 4l2.5 2.5L17 9"/><path d="M20 12v2.2a3.3 3.3 0 0 1-3.3 3.3H4.5"/><path d="M7 20l-2.5-2.5L7 15"/></svg></button>
</div>
<span class="side" aria-hidden="true"></span>
<p class="error" role="alert" hidden><span class="lamp" aria-hidden="true"></span><span></span></p>`;

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/** @param {EventTarget | null} target */
export function elsewhere(target) {
  if (document.querySelector("dialog[open], :popover-open")) return true;
  if (!(target instanceof Element)) return false;
  if (target.closest("textarea, select, [contenteditable='true']")) return true;
  const field = target.closest("input");
  return field !== null && !UNTYPED.includes(field.type);
}

/**
 * @param {Reply} reply
 */
function told(reply) {
  if (!reply.ok) notice(reply.error);
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.innerHTML = MARKUP;
  dress(root, () => mirror.state.playback);
  /** @param {string} name */
  const part = (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`));
  const [heading, line, elapsed, error] = ["title", "marquee", "elapsed", "error"].map(part);
  const errorText = /** @type {HTMLElement} */ (error.lastElementChild);
  const bar = /** @type {HTMLInputElement} */ (part("bar"));
  const seeking = seekBar(bar, elapsed, { send, mirror, t }, () => scale.factor);
  const toggler = /** @type {HTMLButtonElement} */ (part("toggle"));
  const previous = /** @type {HTMLButtonElement} */ (part("previous"));
  const next = /** @type {HTMLButtonElement} */ (part("next"));
  const [tempo, speedPart] = ["tempo", "speed"].map(part);
  const save = saveButton("", "");
  part("channel").append(save);
  /** @type {Map<string, string>} */
  const videos = new Map();
  const bpmPart = /** @type {HTMLElement} */ (tempo.querySelector("b"));
  let named = "";

  function measure() {
    for (const running of line.getAnimations()) running.cancel();
    const first = Object.assign(document.createElement("span"), { textContent: named });
    line.replaceChildren(first);
    if (reducedMotion.matches || heading.scrollWidth <= heading.clientWidth + 1) return;
    const copy = /** @type {HTMLElement} */ (first.cloneNode(true));
    copy.setAttribute("aria-hidden", "true");
    line.append(copy);
    const step = copy.offsetLeft - first.offsetLeft;
    const total = step / MARQUEE_PX_S + MARQUEE_PAUSE_S;
    const start = { transform: "translateX(0)" };
    const frames = [start, { ...start, offset: MARQUEE_PAUSE_S / total }, { transform: `translateX(${-step}px)` }];
    line.animate(frames, { duration: total * 1000, iterations: Infinity });
  }

  function pace() {
    const deck = mirror.state.playback;
    const { coming, done } = mirror.state.transition ?? {};
    const bpm = coming?.grid_out?.bpm ?? done?.grid_in?.bpm ?? tempoOf(deck?.track);
    const speed = speedText(done?.beat ? speedAt(done, since(done, position(mirror))) - 1 : 0);
    const shown = bpmText(bpm);
    if (bpmPart.textContent !== shown) bpmPart.textContent = shown;
    if (speedPart.textContent !== speed) speedPart.textContent = speed;
  }

  function tick() {
    if (!tempo.hidden) pace();
    seeking.tick();
  }

  function draw() {
    const deck = mirror.state.playback;
    const status = deck?.status ?? "idle";
    const shown = deck?.error && status !== "playing" ? "error" : status;
    root.dataset.status = shown;
    part("status").textContent = t(`deck.status.${shown}`);
    const title = deck?.track?.title ?? t("deck.no_record");
    if (title !== named) {
      named = title;
      heading.title = deck?.track ? title : "";
      measure();
    }
    const hint = mirror.state.library?.shelf.length ? "deck.hint" : "deck.hint_empty";
    const channel = /** @type {Element} */ (part("channel").firstElementChild);
    channel.textContent = deck?.track ? deck.track.channel || t("deck.no_channel") : t(hint);
    const length = deck?.track?.duration ?? 0;
    bar.max = String(length);
    bar.disabled = !length;
    part("length").textContent = clock(length);
    const quick = Boolean(deck?.on_top.length);
    root.toggleAttribute("data-pausing", quick || status === "playing" || status === "loading");
    toggler.title = t("deck.with_space", { action: t(quick ? "deck.pause" : ACTIONS[status]) });
    next.disabled = !mirror.state.queue?.items.length;
    const empty = !deck?.track && !mirror.state.queue?.history.length;
    previous.disabled = empty;
    toggler.disabled = empty && !quick;
    part("shuffle").setAttribute("aria-pressed", String(Boolean(mirror.state.queue?.shuffle)));
    part("repeat").setAttribute("aria-pressed", String(Boolean(deck?.repeat)));
    const ref = deck?.track?.ref ?? "";
    const onTrack = deck?.track?.video ?? "";
    const found = videoOn(mirror.state, ref, onTrack);
    if (found) videos.set(ref, found);
    const video = videos.get(ref) ?? onTrack;
    Object.assign(save.dataset, { video, title });
    const trackShown = showsSave(mirror.state, onTrack, false);
    save.hidden = !(showsSave(mirror.state, video, Boolean(videoOf(ref))) || trackShown);
    if (!save.hidden) paintSave(save, mirror.state, t);
    const text = deck?.error ? said(deck.error) : "";
    if (errorText.textContent !== text) errorText.textContent = text;
    error.hidden = !text;
    tick();
  }

  function toggle() {
    send(mirror.state.playback?.on_top.length ? "pause" : "toggle", {}).then(told);
  }

  /** The side of the deck on the two-deck desk, as the visor reads it: B while the next deck is on the left, else A. */
  function readSide() {
    part("side").textContent = root.parentElement?.querySelector("#next_deck[data-left]") ? "B" : "A";
  }

  for (const name of ["previous", "next", "shuffle", "repeat"]) part(name).title = t(`deck.${name}`);
  part("unit").textContent = t("deck.bpm");
  tempo.hidden = !root.closest(".desk");
  bar.setAttribute("aria-label", t("deck.position"));
  previous.addEventListener("click", () => send("previous", {}).then(told));
  next.addEventListener("click", () => send("skip", {}).then(told));
  part("shuffle").addEventListener("click", () => send("shuffle", { on: !mirror.state.queue?.shuffle }).then(told));
  part("repeat").addEventListener("click", () => send("repeat", { on: !mirror.state.playback?.repeat }).then(told));
  toggler.addEventListener("click", toggle);
  pressUnderFinger(part("buttons"), "button");
  save.addEventListener("click", () => pressSave(save, { send, mirror, t }));
  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || elsewhere(event.target)) return;
    if (event.code === "Space") {
      event.preventDefault();
      if (!event.repeat) toggle();
    } else if (event.key === "Escape" && mirror.state.playback?.track && !document.querySelector("#offline:not([hidden])")) {
      event.preventDefault();
      send("stop", {}).then(told);
    }
  });
  document.addEventListener("keyup", (event) => {
    if (event.code === "Space" && !elsewhere(event.target)) event.preventDefault();
  });
  new ResizeObserver(() => requestAnimationFrame(measure)).observe(heading);
  reducedMotion.addEventListener("change", measure);
  document.fonts.ready.then(measure);
  new MutationObserver(readSide).observe(document, { subtree: true, attributeFilter: ["data-left"] });
  readSide();
  mirror.subscribe(draw);
  mirror.hear(tick);
  draw();
}
