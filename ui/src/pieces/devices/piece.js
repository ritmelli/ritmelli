import { said } from "../../texts.js";
import { bolded } from "../bold.js";
import { openModal } from "../overlay.js";

/** @import { Commands } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const DEFAULT = "default";
const CABLE = /cable/i;
const TEXT_VERSION = 2;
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
const GEAR = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><g transform="translate(12 12) scale(.82) translate(-12 -12)"><circle cx="12" cy="12" r="3" vector-effect="non-scaling-stroke"/><path vector-effect="non-scaling-stroke" d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 0 1 0 2.83 2 2 0 0 1-2.83 0l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 0 1-2 2 2 2 0 0 1-2-2v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 0 1-2.83 0 2 2 0 0 1 0-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 0 1-2-2 2 2 0 0 1 2-2h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 0 1 0-2.83 2 2 0 0 1 2.83 0l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 0 1 2-2 2 2 0 0 1 2 2v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 0 1 2.83 0 2 2 0 0 1 0 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 0 1 2 2 2 2 0 0 1-2 2h-.09a1.65 1.65 0 0 0-1.51 1z"/></g></svg>`;
const MARKUP = `
<button class="open" type="button">${GEAR}<span data-text="devices.button"></span></button>
<dialog aria-labelledby="devices-title"><form method="dialog">
<h2 id="devices-title" data-text="devices.button"></h2>
<label><span data-text="devices.mic"></span><select class="mic"></select><small></small></label>
<label><span data-text="devices.headphones"></span><select class="headphones"></select><small></small></label>
<div class="auto-level"><button type="button" aria-describedby="devices-auto-level"><span class="lamp" aria-hidden="true"></span><span data-text="devices.auto_level"></span></button><small id="devices-auto-level"></small></div>
<p class="tips"><span class="lamp" aria-hidden="true"></span><span><span data-text="devices.same_mic"></span>
<span data-text="devices.discord_hint"></span> <span data-text="welcome.game.push_to_talk"></span></span></p>
<div class="usage"><h3 data-text="usage.title"></h3><small></small><button type="button"></button></div>
<p class="said" role="status"></p>
<button class="close" data-text="devices.close"></button>
</form></dialog>`;

/** @param {string} name */
function real(name) {
  return !CABLE.test(name);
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
  const open = /** @type {HTMLButtonElement} */ (root.querySelector(".open"));
  open.title = t("devices.button");
  const dialog = /** @type {HTMLDialogElement} */ (root.querySelector("dialog"));
  const usage = /** @type {HTMLElement} */ (root.querySelector(".usage"));
  const toggle = /** @type {HTMLButtonElement} */ (usage.querySelector("button"));
  const autoLevel = /** @type {HTMLButtonElement} */ (root.querySelector(".auto-level button"));
  const status = /** @type {HTMLElement} */ (root.querySelector(".said"));
  const [mic, headphones] = root.querySelectorAll("select");
  const [micUsed, headphonesUsed, autoLevelSaid, usageSaid] = root.querySelectorAll("small");
  const decibels = new Intl.NumberFormat(document.documentElement.lang, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  let drawn = "";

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
  }

  /** @param {boolean} on */
  function autoLevelText(on) {
    if (!on) return t("devices.auto_level_off");
    const gain = mirror.state.playback?.gain_db;
    if (!gain) return t("devices.auto_level_on");
    const moved = t(gain > 0 ? "devices.auto_level_up" : "devices.auto_level_down", { db: decibels.format(Math.abs(gain)) });
    return `${t("devices.auto_level_on")} ${moved}`;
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
      heard();
      headphonesUsed.textContent = now.active_headphones
        ? t("devices.in_use", { name: now.active_headphones })
        : t("devices.in_use_no_headphones");
    }
    const autoOn = mirror.state.mix?.auto_level ?? true;
    autoLevel.setAttribute("aria-pressed", String(autoOn));
    autoLevelSaid.textContent = autoLevelText(autoOn);
    const { choice } = mirror.state.telemetry ?? {};
    usage.hidden = !choice;
    usageSaid.textContent = t(choice === "on" ? "devices.usage_on" : "devices.usage_off");
    toggle.textContent = t(choice === "on" ? "devices.usage_stop" : "devices.usage_start");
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
  toggle.addEventListener("click", async () => {
    const { choice, text_version: version } = mirror.state.telemetry ?? {};
    const on = choice !== "on";
    if (on && Number(version) < TEXT_VERSION) {
      openModal(/** @type {HTMLDialogElement} */ (document.querySelector("#usage")), toggle);
      return;
    }
    answered(await send("telemetry", { on }), "", "usage.save_failed");
  });
  mirror.subscribe(draw);
  mirror.hear(heard);
  draw();
}
