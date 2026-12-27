import { notice } from "../../notice.js";
import { bolded } from "../bold.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const SAVE_FAILED = "usage.save_failed";

const style = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(style, { href: new URL("piece.css", import.meta.url).href }));

/**
 * @param {string} tag
 * @param {string} text
 */
function written(tag, text) {
  const element = document.createElement(tag);
  element.append(...bolded(text));
  return element;
}

/**
 * The question about usage data and errors. Its keys can open right over the switch that asked it, so the second click
 * of a double click is no answer.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const dialog = Object.assign(document.createElement("dialog"), {
    ariaLabel: t("usage.title"),
    id: root.id,
    className: "glass-floating scrolls",
  });
  const form = Object.assign(document.createElement("form"), { method: "dialog" });
  const no = Object.assign(written("button", t("usage.dont_send")), { className: "glass-key", value: "no" });
  const yes = Object.assign(written("button", t("usage.send")), { className: "glass-key", value: "yes" });
  const choices = document.createElement("div");
  choices.append(no, yes);
  form.append(
    Object.assign(written("h2", t("usage.title")), { tabIndex: -1, autofocus: true }),
    Object.assign(written("p", t("usage.text")), { className: "scroll" }),
    choices,
  );
  dialog.append(form);
  root.replaceWith(dialog);
  refract(dialog, "floating");

  let asked = false;
  function draw() {
    const { choice, text_version: version } = mirror.state.telemetry ?? {};
    const older = choice === "on" && Number(version) < Number(t("usage.version"));
    if (asked || mirror.rev < 0 || !mirror.online || (choice && !older) || document.querySelector("dialog[open]")) return;
    asked = true;
    openModal(dialog, null);
  }

  choices.addEventListener("click", (event) => {
    if (event.detail > 1) event.preventDefault();
  });
  dialog.addEventListener("close", async () => {
    const answer = dialog.returnValue;
    dialog.returnValue = "";
    if (!answer) return;
    const reply = await send("telemetry", { on: answer === "yes", text: t("usage.version") });
    if (!reply.ok) notice({ key: SAVE_FAILED, params: { reason: reply.error }, text: SAVE_FAILED });
  });
  mirror.subscribe(draw);
  draw();
}
