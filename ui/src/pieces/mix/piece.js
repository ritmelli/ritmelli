import { notice } from "../../notice.js";
import { ofPress } from "../../presses.js";
import { icon } from "../icons.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const HOLD_MS = 900;
const EVERY_MS = 110;
const ALONE_EVERY_MS = 400;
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
 * A row shows only while this role may send its command. With the volume alone, as in the remote role, it is called Music
 * and goes out less often, its slider stays on the last level until the state has it or the app refuses it, and a level
 * that waits for its turn goes as the page leaves: at beforeunload, as Firefox closes the page link before pagehide, and
 * at pagehide, as an iPhone has no beforeunload. A page that the browser kept, and brings back, follows the app. So does
 * one whose revision goes back, as the state is then of another session or of an app that opened again.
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
  /** @type {Record<string, {timer: number, go: () => void}>} */
  const later = {};
  /** @type {(() => void)[]} */
  const faders = [];

  /**
   * @param {string} name
   * @param {() => Promise<Reply>} sending
   * @param {(reply: Reply) => void} [replied]
   */
  function soon(name, sending, replied) {
    clearTimeout(later[name]?.timer);
    const go = ofPress(() => {
      delete later[name];
      sentAt[name] = Date.now();
      sending().then((reply) => {
        answered(reply);
        replied?.(reply);
      });
    });
    const every = alone() ? ALONE_EVERY_MS : EVERY_MS;
    if (Date.now() - (sentAt[name] ?? 0) > every) go();
    else later[name] = { timer: setTimeout(go, every), go };
  }

  for (const leaving of ["beforeunload", "pagehide"]) addEventListener(leaving, () => {
    if (!alone()) return;
    for (const { timer, go } of Object.values(later)) {
      clearTimeout(timer);
      go();
    }
  });

  /** @param {number} gain */
  function gainDb(gain) {
    if (gain <= 0) return t("mix.gain_muted");
    return t("mix.gain_db", { db: decibels.format(20 * Math.log10(gain)).replace("-", MINUS) });
  }

  /**
   * @param {"volume" | "monitor_volume" | "mic_volume"} command
   * @param {boolean} cubed
   * @param {() => number} read
   * @param {(gain: number, replied?: (reply: Reply) => void) => void} moved
   */
  function fader(command, cubed, read, moved) {
    const row = /** @type {HTMLElement} */ (root.querySelector(`.${command.replace("_", "-")}`));
    const range = /** @type {HTMLInputElement} */ (row.querySelector("input"));
    const slider = /** @type {HTMLElement} */ (range.parentElement);
    let held = false;
    let release = 0;
    let offThumb = false;
    /** @type {{level: number, rev: number} | null} */
    let edit = null;
    let seen = -1;
    refract(/** @type {HTMLElement} */ (slider.firstElementChild), "droplet");
    /** @param {number} gain */
    const paint = (gain) => {
      slider.style.setProperty("--value", range.value);
      if (cubed) range.setAttribute("aria-valuetext", `${range.value}%, ${gainDb(gain)}`);
    };
    const fromState = () => {
      if (mirror.rev < seen) edit = null;
      seen = mirror.rev;
      const gain = edit && mirror.rev < edit.rev ? edit.level : read();
      range.value = String(Math.round((cubed ? Math.cbrt(gain) : gain) * 100));
      paint(gain);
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
        const mine = { level: gain, rev: Infinity };
        edit = mine;
        moved(gain, ({ ok, rev }) => {
          mine.rev = ok ? rev : -1;
          draw();
        });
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
    addEventListener("pageshow", ({ persisted }) => {
      if (persisted) edit = null;
    });
    faders.push(() => {
      row.hidden = !mirror.caps.includes(command);
      if (!held) fromState();
    });
  }

  function draw() {
    for (const each of [gamepad, game]) each.toggleAttribute("hidden", alone());
    for (const each of [note, music]) each.toggleAttribute("hidden", !alone());
    for (const each of faders) each();
  }

  fader("volume", true, () => now().mix.volume, (level, replied) => {
    soon("volume", () => send("volume", { level }), replied);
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
