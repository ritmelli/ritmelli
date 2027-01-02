import { notice } from "../../notice.js";
import { bolded } from "../bold.js";
import { connected } from "../connected.js";
import { real } from "../devices/piece.js";
import { micReach } from "../mic.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const style = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(style, { href: new URL("piece.css", import.meta.url).href }));

/**
 * @param {string} tag
 * @param {string} text
 */
function written(tag, text) {
  return Object.assign(document.createElement(tag), { textContent: text });
}

/** @param {string} text */
function paragraph(text) {
  const element = document.createElement("p");
  element.append(...bolded(text));
  return element;
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const dialog = Object.assign(document.createElement("dialog"), {
    ariaLabel: t("welcome.title"),
    id: root.id,
    className: "glass-floating scrolls",
  });
  const form = Object.assign(document.createElement("form"), { method: "dialog" });
  const lamp = Object.assign(document.createElement("span"), { className: "lamp" });
  const lines = Object.assign(document.createElement("span"), { className: "lines" });
  const found = Object.assign(document.createElement("p"), { className: "found" });
  found.append(lamp, lines);
  const notReady = written("p", t("devices.line_not_ready"));
  const steps = document.createElement("ol");
  /**
   * @param {string} name
   * @param {...HTMLElement} more
   */
  const step = (name, ...more) => {
    const item = document.createElement("li");
    item.append(written("h3", t(`welcome.${name}.title`)), paragraph(t(`welcome.${name}.text`)), ...more);
    return item;
  };
  /**
   * @param {string} key
   * @param {string} opener
   */
  const opens = (key, opener) => {
    const button = Object.assign(written("button", t(key)), { className: "glass-key", type: "button" });
    button.addEventListener("click", () => /** @type {HTMLElement | null} */ (document.querySelector(opener))?.click());
    return button;
  };
  steps.append(
    step("devices", found, opens("welcome.devices.change", "#devices .open"), notReady),
    step(
      "game",
      Object.assign(paragraph(t("devices.discord_hint")), { className: "tip" }),
      Object.assign(written("p", t("welcome.game.push_to_talk")), { className: "tip" }),
    ),
    step("first", Object.assign(written("button", t("welcome.first.search")), { className: "glass-key", value: "search" })),
    step("phone", opens("welcome.phone.connect", "#pairing-open")),
  );
  const scroll = Object.assign(document.createElement("div"), { className: "scroll" });
  scroll.append(written("p", t("welcome.intro")), steps);
  form.append(
    Object.assign(written("h2", t("welcome.title")), { tabIndex: -1, autofocus: true }),
    scroll,
    Object.assign(written("button", t("welcome.start")), { className: "glass-key close" }),
  );
  dialog.append(form);
  root.replaceWith(dialog);
  refract(dialog, "floating");

  /**
   * @param {string} chosen
   * @param {string} active
   */
  const named = (chosen, active) => (chosen === "default" ? t("welcome.devices.windows_default", { name: active }) : active);

  function devices() {
    const seen = mirror.state.devices;
    const mic = seen && micReach(mirror) !== "off" ? seen.active_mic : null;
    if (!seen || mic === null) {
      const unopened = seen?.active_mic === null && !seen.active_headphones && seen.inputs.some(real);
      return [written("span", t(unopened ? "welcome.devices.not_opened" : "welcome.devices.no_mic"))];
    }
    const headphones = seen.active_headphones && connected(seen, seen.outputs, seen.active_headphones) !== false
      ? named(seen.chosen_headphones, seen.active_headphones)
      : t("welcome.devices.no_headphones");
    return [
      written("span", t("welcome.devices.mic", { name: named(seen.chosen_mic, mic) })),
      written("span", t("welcome.devices.headphones", { name: headphones })),
    ];
  }

  function light() {
    const music = micReach(mirror);
    lamp.dataset.state = music;
    notReady.style.visibility = music === "warn" ? "" : "hidden";
  }

  let asked = false;
  function draw() {
    if (mirror.rev < 0) return;
    const due = !mirror.state.window?.welcome_seen && !mirror.state.library?.shelf.length;
    if (!asked && due) openModal(dialog, null);
    asked = true;
    if (dialog.open) lines.replaceChildren(...devices());
    light();
  }

  dialog.addEventListener("close", async () => {
    if (dialog.returnValue === "search") document.dispatchEvent(new Event("ritmelli:open-search"));
    const reply = await send("dismiss_welcome", {});
    if (!reply.ok) notice(reply.error);
  });
  mirror.subscribe(draw);
  mirror.hear(light);
  draw();
}
