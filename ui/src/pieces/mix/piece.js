import { notice } from "../../notice.js";
import * as pixel from "../../pixel/engine.js";
import { dressMeters, mixer } from "../../pixel/sheets/mix.js";
import { clock, comingIn, crossed, position, since } from "../deck/air.js";
import { icon } from "../icons.js";
import { refract } from "../refraction.js";
import { dressPhoneMeters } from "./vu.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const HOLD_MS = 900;
const EVERY_MS = 110;
const UPRIGHT_THUMB_PX = 24;
const FINGER_PX = 24;
const MINUS = "−";
const NONE = "none";
const PEDAL = "voice-changer";
const DEFAULT_MIX = { volume: 0.6, monitor_volume: 0.6, monitor: true };
const DEFAULT_VOICE = { mic_volume: 1, muted: false };
const LEVELS = /** @type {const} */ (["mic", "track", "out"]);
const FLOOR_DB = -50;
const SWING_DEG = 50;
const SCALE_CURVE = 1.6;
const FALL_SHARE = 0.2;
const STEP_MS = 66;
const STILL_DEG = 0.3;
const DRAWN_DEG = 0.5;
const MARKUP = `
<span class="brand" aria-hidden="true"><b>RITMELLI</b><span data-text="mix.plate"></span></span>
<span class="meters" role="img">
<span class="meter" data-level="mic"><span class="needle"></span><span class="name"></span></span>
<span class="meter" data-level="track"><span class="needle"></span><span class="name" data-text="mix.meter.track"></span></span>
<span class="meter" data-level="out"><span class="needle"></span><span class="name" data-text="mix.meter.out"></span></span>
</span>
<button class="effect" type="button">
<span class="dial" aria-hidden="true"><svg class="marks" viewBox="0 0 40 40"></svg><span class="cap"><span class="pointer"></span></span></span>
<span class="visor"><span class="sr" data-text="mix.effect_label"></span><span class="name"></span><span class="sr delay-sr"></span><span class="delay" aria-hidden="true"></span></span>
<svg class="arrow" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6.5 9.5l5.5 5.5 5.5-5.5"/></svg>
</button>
<div class="sliders">
<div class="volume"><label for="mix-volume">${icon("gamepad")}<span data-text="mix.volume"></span></label>
<span class="slider"><span class="droplet"></span><input id="mix-volume" type="range" min="0" max="100"></span></div>
<div class="monitor-volume"><label for="mix-monitor-volume">${icon("headphones")}<span data-text="mix.monitor_volume"></span></label>
<span class="slider"><span class="droplet"></span><input id="mix-monitor-volume" type="range" min="0" max="100"></span></div>
<div class="mic-volume"><label for="mix-mic-volume">${icon("mic")}<span data-text="mix.mic_volume"></span></label>
<span class="slider"><span class="droplet"></span><input id="mix-mic-volume" type="range" min="0" max="100"></span></div>
</div>
<figure class="crossfader" role="img" hidden>
<span class="side">A</span><span class="rail"><span class="knob"></span></span><span class="side">B</span></figure>
<p class="automatic" hidden><span class="lamp"></span><span data-text="mix.automatic"></span><span class="countdown"></span></p>
<span class="feet" aria-hidden="true"></span>`;

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("piece.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/** @param {Reply} reply */
function answered(reply) {
  if (!reply.ok) notice(reply.error);
}

/** @param {number} db */
function angleOfDb(db) {
  const share = Math.min(Math.max((db - FLOOR_DB) / -FLOOR_DB, 0), 1);
  return SWING_DEG * (2 * share ** SCALE_CURVE - 1);
}

/** @param {number} rms */
function angleOf(rms) {
  return angleOfDb(20 * Math.log10(rms));
}

/**
 * @param {number} index
 * @param {number} total
 */
function dialAngle(index, total) {
  return total > 1 ? -135 + (index * 270) / (total - 1) : 0;
}

function goEffects() {
  const effects = document.getElementById("effects");
  if (!effects) return;
  const target = /** @type {HTMLElement | null} */ (
    effects.querySelector('button[value][aria-pressed="true"]') ?? effects.querySelector("button[value]")
  );
  const behavior = reducedMotion.matches ? "auto" : "smooth";
  if (getComputedStyle(effects).display !== "contents") effects.scrollIntoView({ block: "start", behavior });
  else target?.scrollIntoView({ block: "nearest", behavior });
  target?.focus({ preventScroll: true });
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.setAttribute("aria-label", t("mix.label"));
  root.innerHTML = MARKUP;
  for (const each of /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("[data-text]"))) {
    each.prepend(t(/** @type {string} */ (each.dataset.text)));
  }
  const meters = /** @type {HTMLElement} */ (root.querySelector(".meters"));
  meters.setAttribute("aria-label", t("mix.meters"));
  const voiceMeter = /** @type {HTMLElement} */ (root.querySelector(".meter[data-level=mic]"));
  const voiceName = /** @type {HTMLElement} */ (voiceMeter.querySelector(".name"));
  const needles = LEVELS.map((key) => ({
    key,
    layer: /** @type {HTMLElement} */ (root.querySelector(`.meter[data-level=${key}] .needle`)),
    angle: -SWING_DEG,
    drawn: NaN,
  }));
  let falling = 0;
  let live = false;
  const art = root.closest(".receiver") ? () => pixel.paint(root, mixer(root)) : () => {};
  if (root.closest(".receiver")) dressMeters(root, LEVELS.map((key) => t(`mix.meter.${key}`)));
  const phoneNeedles = root.closest(".desk") ? null : dressPhoneMeters(meters, angleOfDb);
  const effectButton = /** @type {HTMLElement} */ (root.querySelector(".effect"));
  const marks = /** @type {SVGElement} */ (effectButton.querySelector(".marks"));
  const pointer = /** @type {HTMLElement} */ (effectButton.querySelector(".pointer"));
  const effectLabel = /** @type {HTMLElement} */ (effectButton.querySelector(".name"));
  const effectDelay = /** @type {HTMLElement} */ (effectButton.querySelector(".delay"));
  const effectDelaySr = /** @type {HTMLElement} */ (effectButton.querySelector(".delay-sr"));
  let marksCount = 0;
  const crossfader = /** @type {HTMLElement} */ (root.querySelector(".crossfader"));
  const sides = crossfader.querySelectorAll(".side");
  const plate = /** @type {HTMLElement} */ (root.querySelector(".automatic"));
  const countdown = /** @type {HTMLElement} */ (plate.querySelector(".countdown"));
  let onAir = 0;
  /** @type {string | undefined} */
  let brought;
  const decibels = new Intl.NumberFormat(document.documentElement.lang, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  const now = () => ({ mix: mirror.state.mix ?? DEFAULT_MIX, voice: mirror.state.voice ?? DEFAULT_VOICE });
  /** @type {Record<string, number>} */
  const sentAt = {};
  /** @type {Record<string, number>} */
  const later = {};
  /** @type {(() => void)[]} */
  const faders = [];

  /**
   * @param {string} name
   * @param {() => Promise<Reply>} sending
   */
  function soon(name, sending) {
    clearTimeout(later[name]);
    const go = () => {
      sentAt[name] = Date.now();
      sending().then(answered);
    };
    if (Date.now() - (sentAt[name] ?? 0) > EVERY_MS) go();
    else later[name] = setTimeout(go, EVERY_MS);
  }

  /** @param {number} gain */
  function gainDb(gain) {
    if (gain <= 0) return t("mix.gain_muted");
    return t("mix.gain_db", { db: decibels.format(20 * Math.log10(gain)).replace("-", MINUS) });
  }

  /**
   * @param {string} name
   * @param {boolean} cubed
   * @param {() => number} read
   * @param {(gain: number) => void} moved
   */
  function fader(name, cubed, read, moved) {
    const range = /** @type {HTMLInputElement} */ (root.querySelector(`.${name} input`));
    const slider = /** @type {HTMLElement} */ (range.parentElement);
    let held = false;
    let release = 0;
    let offThumb = false;
    refract(/** @type {HTMLElement} */ (slider.firstElementChild), "droplet");
    /** @param {number} gain */
    const paint = (gain) => {
      slider.style.setProperty("--value", range.value);
      if (cubed) range.setAttribute("aria-valuetext", `${range.value}%, ${gainDb(gain)}`);
    };
    const fromState = () => {
      const gain = read();
      range.value = String(Math.round((cubed ? Math.cbrt(gain) : gain) * 100));
      paint(gain);
    };
    range.addEventListener("pointerdown", (event) => {
      const box = range.getBoundingClientRect();
      const upright = box.height > box.width;
      const along = upright ? box.bottom - event.clientY : event.clientX - box.left;
      const flatThumb = parseFloat(getComputedStyle(range).getPropertyValue("--thumb-width"));
      const size = (upright ? UPRIGHT_THUMB_PX : flatThumb) * pixel.scale.factor;
      const thumb = size / 2 + (Number(range.value) / 100) * ((upright ? box.height : box.width) - size);
      offThumb = event.pointerType === "touch" && Math.abs(along - thumb) > FINGER_PX;
    });
    range.addEventListener("keydown", () => {
      offThumb = false;
    });
    range.addEventListener("change", () => {
      if (offThumb) fromState();
    });
    range.addEventListener("input", () => {
      if (offThumb) {
        fromState();
        return;
      }
      held = true;
      clearTimeout(release);
      release = setTimeout(() => {
        held = false;
        draw();
      }, HOLD_MS);
      const gain = (Number(range.value) / 100) ** (cubed ? 3 : 1);
      paint(gain);
      moved(gain);
      art();
    });
    faders.push(() => {
      if (!held) fromState();
    });
  }

  function travel() {
    const { playback, queue, transition } = mirror.state;
    const { done } = transition ?? {};
    const at = position(mirror);
    const share = done ? crossed(done, since(done, at)) : null;
    const x = share === null ? onAir : onAir ? share : 1 - share;
    crossfader.style.setProperty("--x", x.toFixed(3));
    crossfader.setAttribute("aria-label", t("mix.crossfader", { a: Math.round((1 - x) * 100), b: Math.round(x * 100) }));
    sides.forEach((side, index) => side.toggleAttribute("data-on", index === onAir));
    const armed = Boolean(playback?.track && queue?.items.length && !playback.repeat);
    plate.toggleAttribute("data-lit", share !== null || armed);
    plate.toggleAttribute("data-blinking", share !== null);
    const coming = comingIn(mirror);
    const time = coming ? clock(coming.seconds) : "";
    const text = coming ? t("mix.transition_in", { time }) : "";
    if (countdown.textContent !== text) countdown.textContent = text;
    plate.title = share !== null ? t("mix.automatic_happening")
      : coming ? t(coming.beat ? "mix.automatic_in_time" : "mix.automatic_in_volume", { time })
      : armed ? t("mix.automatic_armed")
      : playback?.track && playback.repeat ? t("mix.automatic_repeat") : t("mix.automatic_none");
  }

  function drawEffect() {
    const voice = mirror.state.voice;
    const id = voice?.effect ?? NONE;
    const effects = voice?.effects ?? [];
    const index = effects.findIndex((each) => each.id === id);
    const chosen = effects[index];
    const key = `effect.${id}.name`;
    const named = id === NONE ? t("effects.none") : t(key);
    const base = (named === key ? id : named).replaceAll("\u00AD", "");
    const pedal = id === PEDAL ? voice?.pedal : null;
    const step = pedal?.step ? t(`effects.voice_pedal.${pedal.step}`) : "";
    const picked = voice?.pedal_voice || pedal?.voices[0];
    const detail = pedal ? step || (picked ? picked.charAt(0).toUpperCase() + picked.slice(1).toLowerCase() : "") : "";
    const ms = chosen && chosen.latency_ms > 0 ? Math.round(chosen.latency_ms) : 0;
    const delay = ms ? `, ${t("effects.delay", { ms })}` : "";
    effectButton.toggleAttribute("data-on", id !== NONE);
    effectLabel.textContent = detail ? `${base}: ${detail}` : base;
    effectDelay.textContent = ms ? `${ms} MS` : "";
    effectDelaySr.textContent = delay;
    effectButton.title = root.closest(".desk") ? t("mix.effect_title", { name: base, delay }) : "";
    const total = effects.length + 1;
    if (total !== marksCount) {
      marksCount = total;
      let html = "";
      for (let i = 0; i < total; i++) {
        const rad = (dialAngle(i, total) * Math.PI) / 180;
        const sin = Math.sin(rad);
        const cos = Math.cos(rad);
        html += `<line data-i="${i}" x1="${(20 + 16.4 * sin).toFixed(2)}" y1="${(20 - 16.4 * cos).toFixed(2)}" x2="${(20 + 19.4 * sin).toFixed(2)}" y2="${(20 - 19.4 * cos).toFixed(2)}"/>`;
      }
      marks.innerHTML = html;
    }
    const active = id === NONE ? 0 : index >= 0 ? index + 1 : -1;
    pointer.style.setProperty("--angle", `${dialAngle(Math.max(0, active), total)}deg`);
    for (const line of /** @type {NodeListOf<SVGLineElement>} */ (marks.querySelectorAll("line"))) {
      line.toggleAttribute("data-on", Number(line.dataset.i) === active);
    }
  }

  function draw() {
    const { voice } = now();
    for (const each of faders) each();
    drawEffect();
    voiceMeter.toggleAttribute("data-muted", voice.muted);
    voiceName.textContent = t(voice.muted ? "mix.meter.mic_muted" : "mix.meter.mic");
    if (mirror.rev >= 0) {
      const done = JSON.stringify(mirror.state.transition?.done ?? null);
      if (brought !== undefined && done !== "null" && done !== brought) onAir = 1 - onAir;
      brought = done;
    }
    if (!crossfader.hidden) travel();
    art();
  }

  function heard() {
    clearTimeout(falling);
    let moving = false;
    for (const needle of needles) {
      const target = angleOf(live ? (mirror.meter?.[needle.key] ?? 0) : 0);
      const fall = reducedMotion.matches ? 1 : FALL_SHARE;
      needle.angle = target > needle.angle ? target : needle.angle + (target - needle.angle) * fall;
      if (Math.abs(needle.angle - target) < STILL_DEG) needle.angle = target;
      else moving = true;
      const drawn = Math.round(needle.angle / DRAWN_DEG) * DRAWN_DEG;
      if (drawn === needle.drawn) continue;
      needle.drawn = drawn;
      needle.layer.style.transform = `rotate(${drawn}deg)`;
      phoneNeedles?.(needle.key, drawn);
    }
    if (moving) falling = setTimeout(heard, STEP_MS);
  }

  fader("volume", true, () => now().mix.volume, (level) => {
    soon("volume", () => send("volume", { level }));
  });
  fader(
    "monitor-volume",
    true,
    () => (now().mix.monitor ? now().mix.monitor_volume : 0),
    (level) => {
      soon("monitor_volume", () => send("monitor_volume", { level }));
      if (level > 0 && !now().mix.monitor) soon("monitor", () => send("monitor", { on: true }));
    },
  );
  fader("mic-volume", false, () => now().voice.mic_volume, (level) => {
    soon("mic_volume", () => send("mic_volume", { level }));
  });
  effectButton.addEventListener("click", goEffects);
  crossfader.hidden = plate.hidden = !root.closest(".desk");
  root.addEventListener("focusin", art);
  root.addEventListener("focusout", art);
  mirror.subscribe(() => {
    draw();
    if (mirror.online) return;
    live = false;
    heard();
  });
  mirror.hear(() => {
    live = true;
    heard();
    if (!crossfader.hidden) travel();
  });
  draw();
  heard();
}
