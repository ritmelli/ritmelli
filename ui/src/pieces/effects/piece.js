import { notice } from "../../notice.js";
import { icon } from "../icons.js";
import { covered, onEscape } from "../overlay.js";

/** @import { VoicePedal, VoiceVoiceEffectOption } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const NONE = "none";
const PEDAL = "voice-changer";
const SHORT_IN_GRID = "estourado";
const BEFORE_ANY_USE = ["radio-policia", "robo", "eco"];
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
 * @param {string} tag
 * @param {string} className
 * @param {string} text
 */
function made(tag, className, text) {
  return Object.assign(document.createElement(tag), { className, textContent: text });
}

/**
 * The effects the side panel shows next to Natural: the three most used, as the app counts them with the most used
 * first, completed by those the approved prototype shows before any use. The lit effect of the list, when it is not
 * among them, takes the place of the third.
 * @param {readonly string[]} listed
 * @param {string} used
 * @param {string} on
 */
function mostUsed(listed, used, on) {
  const counted = used.split(",").map((each) => each.split(":")[0]);
  const ids = [...new Set([...counted, ...BEFORE_ANY_USE])].filter((id) => listed.includes(id));
  const three = ids.slice(0, BEFORE_ANY_USE.length);
  return three.includes(on) || !listed.includes(on) ? three : [...three.slice(0, -1), on];
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.setAttribute("aria-label", t("effects.label"));
  const head = made("div", "head", "");
  const groups = made("div", "groups", "");
  const about = made("p", "about", "");
  const changer = made("div", "pedal", "");
  root.append(head, groups, about, changer);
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

  /** @param {string} id */
  function shortName(id) {
    const key = `effect.${id}.short`;
    return t(key) === key ? t(`effect.${id}.name`) : t(key);
  }

  /**
   * @param {string} id
   * @param {string} name
   * @param {string | null | undefined} drawing
   */
  function stompbox(id, name, drawing) {
    const button = Object.assign(document.createElement("button"), { type: "button", value: id, innerHTML: icon(drawing) });
    button.setAttribute("aria-label", name.replaceAll("\u00AD", ""));
    button.append(made("span", "name", name));
    button.addEventListener("click", () => pick(id));
    return button;
  }

  const natural = Object.assign(stompbox(NONE, t("effects.none"), "natural"), { className: "natural" });
  head.append(made("h2", "", t("effects.label")), natural);
  const drawPanel = root.closest(".desk") ? sidePanel() : null;

  /**
   * On the desk Natural shows its 0 key. In the side panel of the wide window the effects rest as Natural and the most
   * used, by their short names, over All, which brings in the whole list with Back by its title; Back and Esc take it
   * away again. When the window changes view, the focus leaves a control the view hides for the one shown in its place.
   * Returns what draws the most used and the count of All.
   */
  function sidePanel() {
    natural.setAttribute("aria-keyshortcuts", "0");
    natural.append(made("kbd", "", "0"));
    const chips = [NONE, ...BEFORE_ANY_USE].map(() => {
      const chip = Object.assign(document.createElement("button"), { type: "button" });
      chip.addEventListener("click", () => pick(chip.value));
      return chip;
    });
    const row = made("div", "most-used", "");
    row.append(...chips);
    const all = Object.assign(made("button", "all", ""), { type: "button" });
    const arrow = made("span", "", "\u25B8");
    arrow.setAttribute("aria-hidden", "true");
    const back = Object.assign(made("button", "back", ""), { type: "button", innerHTML: icon("back") });
    back.setAttribute("aria-label", t("effects.back"));
    const rest = made("div", "rest", "");
    rest.append(made("h2", "", t("effects.label")), row, all);
    root.prepend(rest);
    head.prepend(back);

    /**
     * @param {EventTarget | null} at
     * @param {HTMLElement} [instead]
     */
    function keepFocus(at, instead) {
      if (!(at instanceof HTMLElement) || !root.contains(at) || at.checkVisibility()) return;
      const value = at instanceof HTMLButtonElement ? at.value : "";
      const same = value ? /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll(`button[value="${value}"]`)) : [];
      [instead, ...same, back, all, natural].find((each) => each?.checkVisibility())?.focus();
    }

    /** @param {"open" | "closed"} to */
    function slide(to) {
      root.dataset.slide = to;
      keepFocus(document.activeElement, to === "open" ? back : all);
    }

    all.addEventListener("click", () => slide("open"));
    back.addEventListener("click", () => slide("closed"));
    onEscape("slide", () => back.checkVisibility(), () => slide("closed"));
    root.addEventListener("focusout", (event) => {
      if (!event.relatedTarget) keepFocus(event.target);
    });
    let chipsDrawn = "";
    /**
     * @param {readonly string[]} listed
     * @param {string} on
     */
    return (listed, on) => {
      const ids = [NONE, ...mostUsed(listed, mirror.state.voice?.used ?? "", on)];
      const count = listed.length;
      if (chipsDrawn === `${ids} ${count}`) return;
      chipsDrawn = `${ids} ${count}`;
      chips.forEach((chip, index) => {
        chip.value = ids[index] ?? "";
        chip.hidden = !chip.value;
        chip.textContent = chip.value === NONE ? t("effects.none") : shortName(chip.value);
      });
      all.replaceChildren(t("effects.all", { count }), arrow);
    };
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
    const name = t(`effect.${each.id}.name`);
    const button = stompbox(each.id, name, each.look?.icon);
    const text = t(`effect.${each.id}.desc`) + (each.id === PEDAL ? ` ${t("effects.voice_pedal.how_to")}` : "");
    const said = Object.assign(document.createElement("span"), { id: `effect-${each.id}`, hidden: true });
    said.textContent = button.title = text;
    if (each.id === SHORT_IN_GRID) button.append(made("span", "short", t(`effect.${each.id}.short`)));
    button.append(said);
    if (each.latency_ms > 0) {
      const delay = Object.assign(document.createElement("span"), { id: `${said.id}-delay`, hidden: true });
      delay.textContent = t("effects.delay", { ms: Math.round(each.latency_ms) });
      button.setAttribute("aria-describedby", `${said.id} ${delay.id}`);
      const lit = made("span", "ms", t("effects.ms", { ms: Math.round(each.latency_ms) }));
      lit.insertAdjacentHTML("beforeend", icon("check"));
      button.append(lit, delay);
    } else button.setAttribute("aria-describedby", said.id);
    return button;
  }

  /**
   * @param {readonly VoiceVoiceEffectOption[]} list
   * @param {VoiceVoiceEffectOption | undefined} pedal
   */
  function grouped(list, pedal) {
    /** @type {Map<string, HTMLElement[]>} */
    const byGroup = new Map();
    for (const each of list) {
      byGroup.set(each.group, [...(byGroup.get(each.group) ?? []), described(each)]);
    }
    groups.replaceChildren(...[...byGroup].flatMap(([group, buttons]) => {
      const box = made("div", "group", "");
      box.append(...buttons);
      return [made("h3", "", t(`effect.group.${group}`)), box];
    }));
    const voices = mirror.state.voice?.pedal?.voices ?? [];
    changer.hidden = !pedal;
    changer.replaceChildren(...(pedal ? [described(pedal), display, ...LABEL_KEYS.map((key, index) => voiceButton(voices[index], key))] : []));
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
    const list = effects.filter((each) => each.id !== PEDAL);
    const on = voice?.effect ?? NONE;
    const listed = JSON.stringify(effects.map((each) => [each.id, each.group]));
    if (listed !== drawn) {
      drawn = listed;
      grouped(list, effects.find((each) => each.id === PEDAL));
    }
    if (about.dataset.on !== on) {
      about.dataset.on = on;
      const ms = Math.round(effects.find((each) => each.id === on)?.latency_ms ?? 0);
      const name = on === NONE ? t("effects.none") : t(`effect.${on}.name`);
      about.replaceChildren(made("strong", "", name), made("span", "", t(`effect.${on}.desc`)));
      if (ms > 0) about.append(made("small", "", t("effects.ms", { ms })));
    }
    drawPanel?.(list.map((each) => each.id), on);
    for (const button of /** @type {NodeListOf<HTMLButtonElement>} */ (root.querySelectorAll("button[value]"))) {
      button.setAttribute("aria-pressed", String(button.value === on));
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
}
