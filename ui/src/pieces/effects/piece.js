import { notice } from "../../notice.js";
import { ofPress } from "../../presses.js";
import { icon, iconOf } from "../icons.js";
import { onEscape, pageKeyActs } from "../overlay.js";
import "../sheen.js";
import { switchButton } from "../switch.js";

/** @import { VoiceVoiceEffectOption } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const NONE = "none";
const PEDAL = "voice-changer";
const SHORT_IN_GRID = "estourado";
const BEFORE_ANY_USE = ["radio-policia", "robo", "eco"];
const LABEL_KEYS = ["effects.voice_pedal.voice_low", "effects.voice_pedal.voice_high"];
const EVERY_MS = 110;
const HOLD_MS = 900;
const FINGER_PX = 24;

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
 * The three effects of the row with the lit effect of the list among them: when it is not, it takes the place of the
 * third.
 * @param {readonly string[]} three
 * @param {readonly string[]} listed
 * @param {string} on
 */
function withLit(three, listed, on) {
  return three.includes(on) || !listed.includes(on) ? three : [...three.slice(0, -1), on];
}

/**
 * The effects the side panel shows next to Natural: the three most used, as the app counts them with the most used
 * first, completed by those the approved prototype shows before any use, with the lit effect of the list among them.
 * @param {readonly string[]} listed
 * @param {string} used
 * @param {string} on
 */
function mostUsed(listed, used, on) {
  const counted = used.split(",").map((each) => each.split(":")[0]);
  const ids = [...new Set([...counted, ...BEFORE_ANY_USE])].filter((id) => listed.includes(id));
  return withLit(ids.slice(0, BEFORE_ANY_USE.length), listed, on);
}

/**
 * On the phone the voice changer comes right under the heading, where the approved prototype draws it, so Tab and a
 * screen reader meet it there too.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.setAttribute("aria-label", t("effects.label"));
  const head = made("div", "head", "");
  const groups = made("div", "groups", "");
  const about = made("p", "about", "");
  const changer = made("div", "changer", "");
  root.append(head, ...(mirror.role === "phone" ? [changer, groups, about] : [groups, about, changer]));
  const voiceStep = Object.assign(document.createElement("p"), { id: "voice-step", className: "sr" });
  voiceStep.setAttribute("aria-live", "polite");
  document.body.append(voiceStep);
  let drawn = "";
  let warned = "";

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
   * @param {string} drawing
   */
  function stompbox(id, name, drawing) {
    const button = Object.assign(document.createElement("button"), { type: "button", value: id, innerHTML: drawing });
    button.setAttribute("aria-label", name.replaceAll("\u00AD", ""));
    button.append(made("span", "name", name));
    button.addEventListener("click", () => pick(id));
    return button;
  }

  const natural = Object.assign(stompbox(NONE, t("effects.none"), icon("natural")), { className: "natural" });
  head.append(made("h2", "", t("effects.label")), natural);
  const drawPanel = root.closest(".desk") ? sidePanel() : null;
  const drawChanger = voiceChanger();

  /**
   * On the desk Natural shows its 0 key. In the side panel of the wide window the effects rest as Natural and the most
   * used, by their short names, over All, which brings in the whole list with Back by its title; Back and Esc take it
   * away again. The row keeps its order while it shows, so a click lights the chip in its place: the count orders it
   * again each time it comes into view, as the page opens, as the list closes and as the window turns wide, and
   * meanwhile an effect lit elsewhere takes the place of the third. The list closing orders it at once, as the page may
   * draw no frame while the list is open, and the observer of the row sees no change then. When the window changes
   * view, the focus leaves a control the view hides for the one shown in its place. Returns what draws the most used
   * and the count of All.
   */
  function sidePanel() {
    natural.setAttribute("aria-keyshortcuts", "0");
    natural.append(made("kbd", "", "0"));
    const chips = [NONE, ...BEFORE_ANY_USE].map(() => {
      const chip = Object.assign(document.createElement("button"), { type: "button", className: "sheen" });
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
      [instead, ...same, all, natural].find((each) => each?.checkVisibility())?.focus();
    }

    let shown = /** @type {readonly string[]} */ ([]);
    let shownFor = "";
    let chipsDrawn = "";
    let inView = false;
    const cameBack = () => {
      inView = true;
      shownFor = "";
      draw();
    };

    /** @param {"open" | "closed"} to */
    function slide(to) {
      root.dataset.slide = to;
      keepFocus(document.activeElement, to === "open" ? back : all);
      if (to === "closed") cameBack();
    }

    all.addEventListener("click", () => slide("open"));
    back.addEventListener("click", () => slide("closed"));
    onEscape("slide", () => back.checkVisibility(), () => slide("closed"));
    root.addEventListener("focusout", (event) => {
      if (!event.relatedTarget) keepFocus(event.target);
    });
    new ResizeObserver(() => {
      const now = row.checkVisibility();
      if (now && !inView) cameBack();
      inView = now;
    }).observe(row);
    /**
     * @param {readonly string[]} listed
     * @param {string} on
     */
    return (listed, on) => {
      const fresh = `${listed}` !== shownFor;
      shownFor = `${listed}`;
      shown = fresh ? mostUsed(listed, mirror.state.voice?.used ?? "", on) : withLit(shown, listed, on);
      const ids = [NONE, ...shown];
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
   * The voice changer under its heading: its two voices side by side, Listen to my voice with its switch and the bar of
   * its volume, and a line for the step of the measure of the pitch or Measure my pitch again. A voice is lit only
   * while the voice changer is the effect, and then it is the voice the changer runs with. With the changer off, a
   * voice turns it on: the voice the app keeps at once, the other once the app keeps it. With it on, the other voice
   * switches to it, and the lit one turns it off. Measure my pitch again shows while the changer runs and measures
   * nothing, and when it hides with the focus, the focus goes to the voice next to it. The bar, as the faders of the
   * mixer, sends at most every EVERY_MS, keeps the hand's value for HOLD_MS before it draws the state again, and on a
   * touch moves only from its thumb. The error of the first pedal it draws is from before the page opened, so only one
   * that comes later shows as a notice. Returns what draws it, which hides it all with no pedal.
   */
  function voiceChanger() {
    const voices = made("div", "voices", "");
    const tune = made("p", "tune", "");
    const said = made("span", "", "");
    said.setAttribute("aria-hidden", "true");
    const again = Object.assign(made("button", "again", t("effects.voice_pedal.again")), { type: "button" });
    tune.append(said, again);
    const monitor = switchButton(t("effects.voice_pedal.monitor"));
    const listen = made("label", "", "");
    const named = made("span", "", t("effects.voice_pedal.monitor"));
    named.setAttribute("aria-hidden", "true");
    listen.append(monitor, named);
    const level = Object.assign(document.createElement("input"), { type: "range", min: "0", max: "100" });
    level.setAttribute("aria-label", t("effects.voice_pedal.monitor_volume"));
    const hearing = made("div", "monitor", "");
    hearing.append(listen, level);
    changer.append(made("h2", "", t("effect.voice-changer.name")), voices, hearing, tune);
    const chosen = () => mirror.state.voice?.pedal_voice || mirror.state.voice?.pedal?.voices[0];
    const fromState = () => {
      level.value = String(Math.round(Math.cbrt(mirror.state.voice?.monitor_volume ?? 0) * 100));
      level.style.setProperty("--level", `${level.value}%`);
    };
    let names = "";
    let held = false;
    let release = 0;
    let offThumb = false;
    let sentAt = 0;
    let later = 0;

    /** @param {string} voice */
    function pickVoice(voice) {
      if (voice === chosen()) {
        pick(PEDAL);
        return;
      }
      const off = mirror.state.voice?.effect !== PEDAL;
      send("pedal_voice", { voice }).then(ofPress((reply) => {
        answered(reply);
        if (reply.ok && off) send("voice_effect", { id: PEDAL }).then(answered);
      }));
    }

    again.addEventListener("click", () => {
      const voice = chosen();
      if (voice) send("pedal_voice", { voice }).then(answered);
    });
    monitor.addEventListener("click", () => send("voice_monitor", { on: !mirror.state.voice?.monitor }).then(answered));
    level.addEventListener("pointerdown", (event) => {
      const box = level.getBoundingClientRect();
      const size = parseFloat(getComputedStyle(level).getPropertyValue("--thumb-width"));
      const thumb = size / 2 + (Number(level.value) / 100) * (box.width - size);
      offThumb = event.pointerType === "touch" && Math.abs(event.clientX - box.left - thumb) > FINGER_PX;
    });
    level.addEventListener("keydown", () => {
      offThumb = false;
    });
    level.addEventListener("change", () => {
      if (offThumb) fromState();
    });
    level.addEventListener("input", () => {
      if (offThumb) {
        fromState();
        return;
      }
      held = true;
      clearTimeout(release);
      release = setTimeout(() => {
        held = false;
        fromState();
      }, HOLD_MS);
      level.style.setProperty("--level", `${level.value}%`);
      clearTimeout(later);
      const go = ofPress(() => {
        sentAt = Date.now();
        send("voice_monitor_volume", { level: (Number(level.value) / 100) ** 3 }).then(answered);
      });
      if (Date.now() - sentAt > EVERY_MS) go();
      else later = setTimeout(go, EVERY_MS);
    });

    return () => {
      const voice = mirror.state.voice;
      changer.hidden = !voice?.pedal;
      if (!voice?.pedal) return;
      const pedal = voice.pedal;
      if (`${pedal.voices}` !== names) {
        names = `${pedal.voices}`;
        voices.replaceChildren(...pedal.voices.map((each, index) => {
          const spoken = each.charAt(0).toUpperCase() + each.slice(1).toLowerCase();
          const button = Object.assign(made("button", "", spoken), { type: "button" });
          button.dataset.voice = each;
          button.setAttribute("aria-label", t(LABEL_KEYS[index], { name: spoken }));
          button.addEventListener("click", () => pickVoice(each));
          return button;
        }));
      }
      const on = voice.effect === PEDAL;
      const step = pedal.step ? t(`effects.voice_pedal.${pedal.step}`) : "";
      said.textContent = step;
      tune.dataset.step = pedal.step ?? "";
      tune.style.setProperty("--heard", `${Math.round((pedal.progress ?? 0) * 100)}%`);
      const focused = again === document.activeElement;
      again.hidden = !on || Boolean(pedal.step);
      const kept = chosen();
      for (const button of /** @type {HTMLElement[]} */ ([...voices.children])) {
        button.setAttribute("aria-pressed", String(on && button.dataset.voice === kept));
        if (focused && again.hidden && button.dataset.voice === kept) button.focus();
      }
      if (voiceStep.textContent !== step) voiceStep.textContent = step;
      const error = JSON.stringify(pedal.error);
      if (error !== warned) {
        if (warned && pedal.error) notice(pedal.error);
        warned = error;
      }
      monitor.setAttribute("aria-checked", String(voice.monitor));
      if (!held) fromState();
    };
  }

  /** @param {VoiceVoiceEffectOption} each */
  function described(each) {
    const name = t(`effect.${each.id}.name`);
    const button = stompbox(each.id, name, iconOf(each.look?.icon));
    const text = t(`effect.${each.id}.desc`);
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

  /** @param {readonly VoiceVoiceEffectOption[]} list */
  function grouped(list) {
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
  }

  function draw() {
    const voice = mirror.state.voice;
    const effects = voice?.effects ?? [];
    const list = effects.filter((each) => each.id !== PEDAL);
    const on = voice?.effect ?? NONE;
    const listed = JSON.stringify(effects.map((each) => [each.id, each.group]));
    if (listed !== drawn) {
      drawn = listed;
      grouped(list);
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
    drawChanger();
  }

  document.addEventListener("keydown", (event) => {
    if (event.key !== "0" || !pageKeyActs(event)) return;
    event.preventDefault();
    pick(NONE);
  });
  mirror.subscribe(draw);
  draw();
}
