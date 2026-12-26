import { said } from "../../texts.js";
import { bolded } from "../bold.js";
import { connected, sameDevice } from "../connected.js";
import { icon } from "../icons.js";
import { openModal } from "../overlay.js";
import { partOf } from "../part.js";
import { refract } from "../refraction.js";
import { switchButton } from "../switch.js";

/** @import { Commands } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const DEFAULT = "default";
const CABLE = /cable/i;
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
<span class="pick">${icon("mic")}<select id="devices-mic" aria-describedby="devices-mic-used devices-mic-state"></select>${icon("up-down")}</span>
<small class="used" id="devices-mic-used"></small>
<small class="heard" id="devices-mic-state"><span class="dot" aria-hidden="true"></span><span></span></small>
<span class="level" aria-hidden="true"><span></span></span></section>
<section><label for="devices-headphones" data-text="devices.headphones"></label>
<span class="pick">${icon("headset")}<select id="devices-headphones" aria-describedby="devices-headphones-used"></select>${icon("up-down")}</span>
<small class="used" id="devices-headphones-used"></small></section>
<label class="toggle auto-level"><span aria-hidden="true" data-text="devices.auto_level"></span><small id="devices-auto-level"></small></label>
<label class="toggle usage"><span aria-hidden="true" data-text="devices.usage"></span><small id="devices-usage" data-text="devices.usage_text"></small></label>
<p class="tips" data-text="devices.same_mic"></p>
</div>
<p class="said" role="status"></p></form></dialog>`;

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
 * The button of the devices and their dialog of floating glass. The dot on the button is ruby while the voice is muted
 * or no microphone is open, amber while the filter of the microphone reads none of the music, and green otherwise. The
 * line under the microphone says the same but for the mute, and hides while no meter tells whether the filter reads
 * the music of the open microphone. A chosen device that is not connected stays the selected line of its list, so that
 * a pick of the one in use is a change, and a line under the list names the one in use. The row of the usage data skips
 * the second click of a double click, whose first one turned the switch off: it would ask the question again. The switch
 * alone would miss it: a browser can pass a click on the caption on to it without its count.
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
  const micState = found(".heard > span:last-child");
  const [mic, headphones] = root.querySelectorAll("select");
  const [micUsed, headphonesUsed] = /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll(".used"));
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
    const now = mirror.state.devices ?? NO_DEVICES;
    const micOpen = connected(now, now.inputs, now.active_mic) !== false;
    const readers = mirror.meter?.readers;
    const reach = readers ? "devices.line_ready" : "devices.line_not_ready";
    const text = !micOpen ? t("devices.line_used", { name: t("devices.none") }) : readers === undefined ? "" : t(reach);
    if (micState.textContent !== text) micState.textContent = text;
    const music = !micOpen ? "off" : readers === undefined ? "" : readers ? "ok" : "warn";
    micDot.dataset.state = music;
    openDot.dataset.state = mirror.state.voice?.muted ? "off" : music || "ok";
    if (dialog.open && !document.hidden) level.style.transform = `scaleX(${share(mirror.meter?.mic ?? 0)})`;
  }

  /**
   * Fills a list and the line under it. In used, null is no device in use, and an empty text leaves the line out.
   * @param {HTMLSelectElement} select
   * @param {HTMLElement} line
   * @param {HTMLOptionElement[]} options
   * @param {string} chosen
   * @param {boolean} gone
   * @param {string | null} used
   * @param {HTMLOptionElement | null} none
   */
  function choices(select, line, options, chosen, gone, used, none) {
    const kept = options.every(({ value }) => value !== chosen);
    select.replaceChildren(...options);
    if (kept) {
      const name = gone ? t("devices.disconnected", { name: chosen }) : chosen;
      select.insertBefore(new Option(name, chosen), none);
    }
    select.value = chosen;
    const told = kept && used !== "" && (used === null || !sameDevice(used, chosen));
    line.textContent = told ? t("devices.line_used", { name: used ?? t("devices.none") }) : "";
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
      const micGone = connected(now, now.inputs, now.chosen_mic) === false;
      const micNow = connected(now, now.inputs, now.active_mic) ? now.active_mic : "";
      const headphonesGone = connected(now, now.outputs, now.chosen_headphones) === false;
      const usedConnected = connected(now, now.outputs, now.active_headphones);
      const headphonesNow = usedConnected ? now.active_headphones : usedConnected === false ? null : "";
      const inputs = now.inputs.filter(real);
      const own = now.default_input && !real(now.default_input) ? inputs[0] : now.default_input;
      const ownMic = new Option(t("devices.windows_default", { name: own ?? nothing }), DEFAULT);
      const mics = [ownMic, ...inputs.map((name) => new Option(name, name))];
      choices(mic, micUsed, mics, now.chosen_mic, micGone, micNow, null);
      const defaultOut = now.default_output && real(now.default_output) ? now.default_output : nothing;
      const ownOut = new Option(t("devices.windows_default", { name: defaultOut }), DEFAULT);
      const none = new Option(t("devices.no_headphones"), "");
      const outputs = [ownOut, ...now.outputs.filter(real).map((name) => new Option(name, name)), none];
      choices(headphones, headphonesUsed, outputs, now.chosen_headphones, headphonesGone, headphonesNow, none);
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
  usage.addEventListener("click", (event) => {
    if (event.detail < 2) return;
    event.preventDefault();
    event.stopPropagation();
  }, true);
  usageSwitch.addEventListener("click", async () => {
    if (mirror.state.telemetry?.choice !== "on") {
      openModal(/** @type {HTMLDialogElement} */ (document.querySelector("#usage")), usageSwitch);
      return;
    }
    answered(await send("telemetry", { on: false, text: t("usage.version") }), "", "usage.save_failed");
  });
  mirror.subscribe(draw);
  mirror.hear(heard);
  draw();
  return { open, name: partOf(root, ".open > [data-text]") };
}
