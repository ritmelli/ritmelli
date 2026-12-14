import { said } from "../../texts.js";
import { bolded } from "../bold.js";
import { icon } from "../icons.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";
import { switchButton } from "../switch.js";

/** @import { Commands } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const DEFAULT = "default";
const CABLE = /cable/i;
const TEXT_VERSION = 2;
const FLOOR_DB = -50;
const NO_DEVICES = {
  chosen_mic: DEFAULT,
  chosen_headphones: DEFAULT,
  active_mic: null,
  active_headphones: null,
  inputs: [],
  outputs: [],
  default_input: null,
  default_output: null,
};
const MARKUP = `
<button class="open" type="button">${icon("headset")}<span class="dot" aria-hidden="true"></span><span data-text="devices.button"></span></button>
<dialog class="glass-floating" aria-labelledby="devices-title"><form method="dialog">
<header><h2 id="devices-title" data-text="devices.button"></h2><button class="close">${icon("x")}</button></header>
<div class="roll">
<section><label for="devices-mic" data-text="devices.mic"></label>
<span class="pick">${icon("mic")}<select id="devices-mic" aria-describedby="devices-mic-in-use"></select>${icon("up-down")}</span>
<small class="heard" id="devices-mic-in-use"><span class="dot" aria-hidden="true"></span><span></span></small>
<span class="level" aria-hidden="true"><span></span></span></section>
<section><label for="devices-headphones" data-text="devices.headphones"></label>
<span class="pick">${icon("headset")}<select id="devices-headphones" aria-describedby="devices-headphones-in-use"></select>${icon("up-down")}</span><small id="devices-headphones-in-use"></small></section>
<label class="toggle auto-level"><span aria-hidden="true" data-text="devices.auto_level"></span><small id="devices-auto-level"></small></label>
<label class="toggle usage"><span aria-hidden="true" data-text="devices.usage"></span><small id="devices-usage" data-text="devices.usage_text"></small></label>
<p class="tips"><span data-text="devices.same_mic"></span>
<span data-text="devices.discord_hint"></span> <span data-text="welcome.game.push_to_talk"></span></p>
<p class="said" role="status"></p>
</div></form></dialog>`;

/** @param {string} name */
function real(name) {
  return !CABLE.test(name);
}

/**
 * The share of the level bar that a level of the microphone fills: none at FLOOR_DB or under, all of it at full scale.
 * @param {number} rms
 */
function share(rms) {
  return Math.min(1, Math.max(0, 1 - (20 * Math.log10(rms)) / FLOOR_DB));
}

/**
 * @param {HTMLSelectElement} select
 * @param {HTMLOptionElement[]} options
 * @param {string} chosen
 * @param {string | null} used
 */
function choices(select, options, chosen, used) {
  select.replaceChildren(...options);
  select.value = [chosen, used].find((value) => options.some((each) => each.value === value)) ?? DEFAULT;
}

/**
 * The button of the devices and their dialog of floating glass. The dot on the button is ruby while the voice is muted
 * or no microphone is open, amber while the filter of the microphone reads none of the music, and green otherwise. The
 * dot of the line under the microphone says the same but for the mute, and hides while no meter tells whether the
 * filter reads the music of the open microphone, as in --mock.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const sheet = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), sheet));
  root.innerHTML = MARKUP;
  for (const each of /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("[data-text]"))) {
    each.prepend(...bolded(t(/** @type {string} */ (each.dataset.text))));
  }
  const found = (/** @type {string} */ selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const open = /** @type {HTMLButtonElement} */ (found(".open"));
  open.title = t("devices.button");
  found(".close").setAttribute("aria-label", t("devices.close"));
  const dialog = /** @type {HTMLDialogElement} */ (found("dialog"));
  const usage = found(".usage");
  const usageSwitch = switchButton(t("devices.usage"));
  usageSwitch.setAttribute("aria-describedby", "devices-usage");
  usage.append(usageSwitch);
  const autoLevel = switchButton(t("devices.auto_level"));
  autoLevel.setAttribute("aria-describedby", "devices-auto-level");
  found(".auto-level").append(autoLevel);
  const [status, autoLevelSaid, level] = [found(".said"), found("#devices-auto-level"), found(".level > span")];
  const [openDot, micDot] = /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll(".dot"));
  const micUsed = found(".heard > span:last-child");
  const headphonesUsed = found("section + section > small");
  const [mic, headphones] = root.querySelectorAll("select");
  const decibels = new Intl.NumberFormat(document.documentElement.lang, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
    signDisplay: "exceptZero",
  });
  let drawn = "";
  refract(dialog, "floating");

  /**
   * @param {Reply} reply
   * @param {string} done
   * @param {string} failed
   */
  function answered(reply, done, failed) {
    status.textContent = reply.ok ? done : t(failed, { reason: said(reply.error) });
    status.classList.toggle("refused", !reply.ok);
  }

  function heard() {
    const name = mirror.state.devices?.active_mic;
    const readers = mirror.meter?.readers;
    const reach = readers ? "devices.in_use_ready" : "devices.in_use_not_ready";
    const text = t(!name || readers === undefined ? "devices.in_use" : reach, { name: name ?? t("devices.none") });
    if (micUsed.textContent !== text) micUsed.textContent = text;
    const music = !name ? "off" : readers === undefined ? "" : readers ? "ok" : "warn";
    micDot.dataset.state = music;
    openDot.dataset.state = mirror.state.voice?.muted ? "off" : music || "ok";
    if (dialog.open && !document.hidden) level.style.transform = `scaleX(${share(mirror.meter?.mic ?? 0)})`;
  }

  /** @param {boolean} on */
  function autoLevelText(on) {
    const gain = mirror.state.playback?.gain_db;
    const what = t("devices.auto_level_text");
    return on && gain ? `${what} · ${t("devices.auto_level_now", { db: decibels.format(gain) })}` : what;
  }

  function draw() {
    const now = mirror.state.devices ?? NO_DEVICES;
    const seen = JSON.stringify(now);
    if (seen !== drawn) {
      drawn = seen;
      const nothing = t("devices.none");
      const inputs = now.inputs.filter(real);
      const own = now.default_input && !real(now.default_input) ? inputs[0] : now.default_input;
      const ownMic = new Option(t("devices.windows_default", { name: own ?? nothing }), DEFAULT);
      choices(mic, [ownMic, ...inputs.map((name) => new Option(name))], now.chosen_mic, now.active_mic);
      const ownOut = new Option(t("devices.windows_default", { name: now.default_output ?? nothing }), DEFAULT);
      const outputs = now.outputs.filter(real).map((name) => new Option(name));
      const none = new Option(t("devices.no_headphones"), "");
      choices(headphones, [ownOut, ...outputs, none], now.chosen_headphones, now.active_headphones);
      headphonesUsed.textContent = now.active_headphones
        ? t("devices.in_use", { name: now.active_headphones })
        : t("devices.in_use_no_headphones");
    }
    const autoOn = mirror.state.mix?.auto_level ?? true;
    autoLevel.setAttribute("aria-checked", String(autoOn));
    autoLevelSaid.textContent = autoLevelText(autoOn);
    const { choice } = mirror.state.telemetry ?? {};
    usage.hidden = !choice;
    usageSwitch.setAttribute("aria-checked", String(choice === "on"));
    heard();
  }

  /** @param {Commands["choose_devices"]["args"]} args */
  async function choose(args) {
    mic.disabled = headphones.disabled = true;
    status.textContent = t("devices.switching");
    status.classList.remove("refused");
    const reply = await send("choose_devices", args);
    mic.disabled = headphones.disabled = false;
    drawn = "";
    draw();
    answered(reply, t("devices.switched"), "devices.switch_failed");
  }

  open.addEventListener("click", () => {
    status.textContent = "";
    openModal(dialog, open);
  });
  mic.addEventListener("change", () => choose({ mic: mic.value }));
  headphones.addEventListener("change", () => choose({ headphones: headphones.value }));
  autoLevel.addEventListener("click", async () => {
    const reply = await send("auto_level", { on: !(mirror.state.mix?.auto_level ?? true) });
    status.textContent = reply.ok ? "" : said(reply.error);
    status.classList.toggle("refused", !reply.ok);
  });
  usageSwitch.addEventListener("click", async () => {
    const { choice, text_version: version } = mirror.state.telemetry ?? {};
    const on = choice !== "on";
    if (on && Number(version) < TEXT_VERSION) {
      openModal(/** @type {HTMLDialogElement} */ (document.querySelector("#usage")), usageSwitch);
      return;
    }
    answered(await send("telemetry", { on }), "", "usage.save_failed");
  });
  mirror.subscribe(draw);
  mirror.hear(heard);
  draw();
}
