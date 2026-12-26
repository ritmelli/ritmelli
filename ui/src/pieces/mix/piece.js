import { notice } from "../../notice.js";
import { NO_REPLY } from "../../send.js";
import { icon } from "../icons.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */
/** @typedef {{level: number, at: number, known: number[], gone: boolean}} Edit */
/** @typedef {Edit & {sent: number}} Kept */

const HOLD_MS = 900;
const EVERY_MS = 110;
const ALONE_EVERY_MS = 400;
const KEPT_MS = 5000;
const FINGER_PX = 24;
const MINUS = "−";
const DEFAULT_MIX = { volume: 0.6, monitor_volume: 0.6, monitor: true };
const DEFAULT_VOICE = { mic_volume: 1 };
const MARKUP = `<h2 id="mix-title" data-text="mix.label"></h2>
<div class="sliders">
<div class="volume"><label for="mix-volume">${icon("gamepad")}<span data-text="mix.volume"></span>${icon("music")}<span data-text="mix.music"></span></label>
<span class="slider"><span class="droplet"></span><input id="mix-volume" type="range" min="0" max="100"></span></div>
<div class="monitor-volume"><label for="mix-monitor-volume">${icon("headphones")}<span data-text="mix.monitor_volume"></span></label>
<span class="slider"><span class="droplet"></span><input id="mix-monitor-volume" type="range" min="0" max="100"></span></div>
<div class="mic-volume"><label for="mix-mic-volume">${icon("mic")}<span data-text="mix.mic_volume"></span></label>
<span class="slider"><span class="droplet"></span><input id="mix-mic-volume" type="range" min="0" max="100"></span></div>
</div>`;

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

/**
 * @param {string} name
 * @param {Kept | null} edit
 */
function keep(name, edit) {
  try {
    if (edit) sessionStorage.setItem(`mix.${name}`, JSON.stringify(edit));
    else sessionStorage.removeItem(`mix.${name}`);
  } catch {
    return;
  }
}

/**
 * @param {string} name
 * @returns {Kept | null}
 */
function takeKept(name) {
  try {
    return JSON.parse(sessionStorage.getItem(`mix.${name}`) ?? "null");
  } catch {
    return null;
  } finally {
    keep(name, null);
  }
}

/** @param {Edit} edit */
function fresh({ at }) {
  return Math.abs(Date.now() - at) < KEPT_MS;
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.setAttribute("aria-labelledby", "mix-title");
  root.innerHTML = MARKUP;
  for (const each of /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("[data-text]"))) {
    each.prepend(t(/** @type {string} */ (each.dataset.text)));
  }
  const decibels = new Intl.NumberFormat(document.documentElement.lang, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  const [gamepad, game, note, music] = /** @type {Element} */ (root.querySelector(".volume label")).children;
  const alone = () => !mirror.caps.includes("monitor_volume");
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
   * @param {(reply: Reply) => void} [replied]
   */
  function soon(name, sending, replied) {
    clearTimeout(later[name]);
    const go = () => {
      sentAt[name] = Date.now();
      sending().then((reply) => {
        answered(reply);
        replied?.(reply);
      });
    };
    const every = alone() ? ALONE_EVERY_MS : EVERY_MS;
    if (Date.now() - (sentAt[name] ?? 0) > every) go();
    else later[name] = setTimeout(go, every);
  }

  /** @param {number} gain */
  function gainDb(gain) {
    if (gain <= 0) return t("mix.gain_muted");
    return t("mix.gain_db", { db: decibels.format(20 * Math.log10(gain)).replace("-", MINUS) });
  }

  /**
   * @param {"volume" | "monitor_volume" | "mic_volume"} command
   * @param {boolean} cubed
   * @param {() => number} read
   * @param {(gain: number, going?: () => void, replied?: (reply: Reply) => void) => void} moved
   */
  function fader(command, cubed, read, moved) {
    const row = /** @type {HTMLElement} */ (root.querySelector(`.${command.replace("_", "-")}`));
    const range = /** @type {HTMLInputElement} */ (row.querySelector("input"));
    const slider = /** @type {HTMLElement} */ (range.parentElement);
    let held = false;
    let release = 0;
    let offThumb = false;
    /** @type {(Edit & {rev: number, unanswered: boolean}) | null} */
    let edit = null;
    /** @type {Kept | null} */
    let kept = null;
    refract(/** @type {HTMLElement} */ (slider.firstElementChild), "droplet");
    /** @param {number} gain */
    const paint = (gain) => {
      slider.style.setProperty("--value", range.value);
      if (cubed) range.setAttribute("aria-valuetext", `${range.value}%, ${gainDb(gain)}`);
    };
    const fromState = () => {
      const gain = edit && mirror.rev < edit.rev ? edit.level : read();
      range.value = String(Math.round((cubed ? Math.cbrt(gain) : gain) * 100));
      paint(gain);
    };
    /** @param {Edit} change */
    const stay = ({ level, at, known, gone }) => {
      const mine = { level, at, known, gone, rev: Infinity, unanswered: true };
      edit = mine;
      moved(level, () => {
        mine.gone = true;
        known.push(level);
      }, (reply) => {
        mine.rev = reply.ok ? reply.rev : -1;
        mine.unanswered = !reply.ok && reply.error.key === NO_REPLY;
        draw();
      });
    };
    const settleKept = () => {
      if (!kept || mirror.rev < 0) return;
      const last = kept;
      kept = edit = null;
      if (fresh(last) && (read() === last.level ? !last.gone : last.known.includes(read()))) stay(last);
    };
    range.addEventListener("pointerdown", (event) => {
      const box = range.getBoundingClientRect();
      const size = parseFloat(getComputedStyle(range).getPropertyValue("--thumb-width"));
      const thumb = size / 2 + (Number(range.value) / 100) * (box.width - size);
      offThumb = event.pointerType === "touch" && Math.abs(event.clientX - box.left - thumb) > FINGER_PX;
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
      const gain = (Number(range.value) / 100) ** (cubed ? 3 : 1);
      paint(gain);
      if (alone()) {
        kept = null;
        const seen = mirror.rev < 0 ? [] : [read()];
        stay({ level: gain, at: Date.now(), known: [...new Set([...(edit?.known ?? []), ...seen])], gone: false });
        return;
      }
      held = true;
      clearTimeout(release);
      release = setTimeout(() => {
        held = false;
        draw();
      }, HOLD_MS);
      moved(gain);
    });
    faders.push(() => {
      row.hidden = !mirror.caps.includes(command);
      settleKept();
      if (edit && !edit.unanswered && mirror.rev >= edit.rev) edit = null;
      if (!held) fromState();
    });
    addEventListener("pagehide", () => {
      if (!alone()) return;
      clearTimeout(later[command]);
      const last = edit?.unanswered ? edit : null;
      keep(command, last && { level: last.level, at: last.at, known: last.known, gone: last.gone, sent: sentAt[command] });
    });
    addEventListener("pageshow", ({ persisted }) => {
      if (!persisted || !edit?.unanswered || mirror.rev >= edit.rev) return;
      if (fresh(edit)) return location.reload();
      edit = null;
      draw();
    });
    kept = takeKept(command);
    if (!kept) return;
    sentAt[command] = kept.sent;
    edit = { ...kept, rev: Infinity, unanswered: true };
  }

  function draw() {
    for (const each of [gamepad, game]) each.toggleAttribute("hidden", alone());
    for (const each of [note, music]) each.toggleAttribute("hidden", !alone());
    for (const each of faders) each();
  }

  fader("volume", true, () => now().mix.volume, (level, going, replied) => {
    soon("volume", () => {
      going?.();
      return send("volume", { level });
    }, replied);
  });
  fader(
    "monitor_volume",
    true,
    () => (now().mix.monitor ? now().mix.monitor_volume : 0),
    (level) => {
      soon("monitor_volume", () => send("monitor_volume", { level }));
      if (level > 0 && !now().mix.monitor) soon("monitor", () => send("monitor", { on: true }));
    },
  );
  fader("mic_volume", false, () => now().voice.mic_volume, (level) => {
    soon("mic_volume", () => send("mic_volume", { level }));
  });
  mirror.subscribe(draw);
  draw();
}
