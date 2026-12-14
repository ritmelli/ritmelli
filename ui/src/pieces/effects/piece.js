import { notice } from "../../notice.js";
import { dressMini } from "../../pixel/sheets/mini-pedals.js";
import { dress } from "../../pixel/sheets/stompboxes.js";
import { covered } from "../overlay.js";

/** @import { VoicePedal, VoiceVoiceEffectOption } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const NONE = "none";
const PEDAL = "voice-changer";
const BLOCKS = 6;
const LABEL_KEYS = ["effects.voice_pedal.voice_low", "effects.voice_pedal.voice_high"];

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
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.setAttribute("aria-label", t("effects.label"));
  const halves = [0, 1].map(() => Object.assign(document.createElement("div"), { className: "half" }));
  root.append(...halves);
  const display = Object.assign(document.createElement("p"), { className: "display" });
  display.setAttribute("aria-hidden", "true");
  const voiceStep = Object.assign(document.createElement("p"), { id: "voice-step", className: "sr" });
  voiceStep.setAttribute("aria-live", "polite");
  document.body.append(voiceStep);
  let drawn = "";
  let warned = JSON.stringify(null);

  /** @param {string} id */
  function pick(id) {
    const on = mirror.state.voice?.effect ?? NONE;
    const wanted = id === on ? NONE : id;
    if (wanted !== on) send("voice_effect", { id: wanted }).then(answered);
  }

  /**
   * @param {string} id
   * @param {string} name
   */
  function stompbox(id, name) {
    const button = Object.assign(document.createElement("button"), { type: "button", value: id, textContent: name });
    button.setAttribute("aria-label", name.replaceAll("\u00AD", ""));
    button.addEventListener("click", () => pick(id));
    return button;
  }

  /**
   * @param {string} name
   * @param {string} key
   */
  function voiceButton(name, key) {
    const spoken = name.charAt(0).toUpperCase() + name.slice(1).toLowerCase();
    const button = Object.assign(document.createElement("button"), { type: "button", textContent: spoken });
    button.dataset.voice = name;
    button.setAttribute("aria-label", t(key, { name: spoken }));
    button.addEventListener("click", () => send("pedal_voice", { voice: name }).then(answered));
    return button;
  }

  /** @param {VoiceVoiceEffectOption} each */
  function described(each) {
    const button = stompbox(each.id, t(`effect.${each.id}.name`));
    const text = t(`effect.${each.id}.desc`) + (each.id === PEDAL ? ` ${t("effects.voice_pedal.how_to")}` : "");
    const said = Object.assign(document.createElement("span"), { id: `effect-${each.id}`, hidden: true });
    said.textContent = button.title = text;
    button.setAttribute("aria-describedby", said.id);
    button.append(said);
    if (each.look) {
      button.style.setProperty("--color", each.look.color);
      button.style.setProperty("--ink", each.look.ink);
    }
    if (each.latency_ms > 0) {
      const delay = Object.assign(document.createElement("span"), { id: `${said.id}-delay`, className: "delay" });
      delay.textContent = t("effects.delay", { ms: Math.round(each.latency_ms) });
      button.setAttribute("aria-describedby", `${said.id} ${delay.id}`);
      button.append(delay);
    }
    if (each.id !== PEDAL) return button;
    const voices = mirror.state.voice?.pedal?.voices ?? [];
    const box = Object.assign(document.createElement("div"), { className: "pedal" });
    box.append(button, display, ...LABEL_KEYS.map((key, index) => voiceButton(voices[index], key)));
    return box;
  }

  /** @param {readonly VoiceVoiceEffectOption[]} effects */
  function lay(effects) {
    /** @type {Map<string, HTMLElement[]>} */
    const groups = new Map();
    for (const each of effects) groups.set(each.group, [...(groups.get(each.group) ?? []), described(each)]);
    /** @type {HTMLElement[][]} */
    const parts = [[stompbox(NONE, t("effects.none"))], []];
    let before = 0;
    for (const [group, buttons] of groups) {
      const box = Object.assign(document.createElement("div"), { className: "group" });
      box.append(Object.assign(document.createElement("h3"), { textContent: t(`effect.group.${group}`) }), ...buttons);
      parts[before < effects.length / 2 ? 0 : 1].push(box);
      before += buttons.length;
    }
    halves.forEach((half, index) => half.replaceChildren(...parts[index]));
  }

  /**
   * @param {VoicePedal} pedal
   * @param {string} chosen
   */
  function drawPedal(pedal, chosen) {
    const step = pedal.step ? t(`effects.voice_pedal.${pedal.step}`) : "";
    display.dataset.step = pedal.step ?? "";
    display.textContent = (step || chosen).toUpperCase();
    if (pedal.step === "listening") {
      const filled = Math.round((pedal.progress ?? 0) * BLOCKS);
      const blocks = Object.assign(document.createElement("span"), { className: "blocks" });
      for (let index = 0; index < BLOCKS; index++) {
        blocks.appendChild(document.createElement("i")).toggleAttribute("data-on", index < filled);
      }
      display.append(blocks);
    }
    for (const button of /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("[data-voice]"))) {
      button.setAttribute("aria-pressed", String(button.dataset.voice === chosen));
    }
    if (voiceStep.textContent !== step) voiceStep.textContent = step;
    const error = JSON.stringify(pedal.error);
    if (error !== warned) {
      warned = error;
      if (pedal.error) notice(pedal.error);
    }
  }

  function draw() {
    const voice = mirror.state.voice;
    const effects = voice?.effects ?? [];
    const listed = JSON.stringify(effects.map((each) => [each.id, each.group]));
    if (listed !== drawn) {
      drawn = listed;
      lay(effects);
    }
    for (const button of root.querySelectorAll("button")) {
      button.setAttribute("aria-pressed", String(button.value === (voice?.effect ?? NONE)));
      button.toggleAttribute("data-asked", button.value === voice?.asked);
    }
    if (voice?.pedal) drawPedal(voice.pedal, voice.pedal_voice || voice.pedal.voices[0]);
  }

  document.addEventListener("keydown", (event) => {
    const held = event.ctrlKey || event.metaKey || event.altKey;
    if (event.key !== "0" || event.repeat || held || covered(event.target)) return;
    event.preventDefault();
    pick(NONE);
  });
  mirror.subscribe(draw);
  draw();
  dressMini(root, () => mirror.state.voice?.effects ?? []);
  dress(root, () => mirror.state.voice?.effects ?? []);
}
