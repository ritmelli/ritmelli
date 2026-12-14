import { notice } from "../../notice.js";
import { openModal } from "../overlay.js";

/** @import { Tools } from "../../main.js" */

const POWER = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M12 3v8"/><path d="M6.6 6.6a7.5 7.5 0 1 0 10.8 0"/></svg>`;

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const style = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), style));
  const button = Object.assign(document.createElement("button"), { title: t("shutdown.hint"), innerHTML: POWER });
  button.append(Object.assign(document.createElement("span"), { textContent: t("shutdown.button") }));
  const title = Object.assign(document.createElement("h2"), { id: "confirm-title", textContent: t("shutdown.title") });
  const no = Object.assign(document.createElement("button"), {
    className: "no",
    textContent: t("shutdown.cancel"),
  });
  const yes = Object.assign(document.createElement("button"), {
    className: "yes",
    value: "yes",
    textContent: t("shutdown.button"),
  });
  const choices = Object.assign(document.createElement("div"), { className: "choices" });
  choices.append(no, yes);
  const form = Object.assign(document.createElement("form"), { method: "dialog" });
  form.append(title, Object.assign(document.createElement("p"), { textContent: t("shutdown.text") }), choices);
  const dialog = Object.assign(document.createElement("dialog"), { id: "confirm" });
  dialog.setAttribute("aria-labelledby", title.id);
  dialog.append(form);
  const closing = Object.assign(document.createElement("div"), { className: "closing", hidden: true, popover: "manual" });
  closing.setAttribute("role", "status");
  const card = Object.assign(document.createElement("div"), { className: "card" });
  card.append(
    Object.assign(document.createElement("h2"), { textContent: t("shutdown.off") }),
    Object.assign(document.createElement("p"), { textContent: t("shutdown.off_text") }),
  );
  closing.append(card);
  root.append(button, dialog, closing);

  button.addEventListener("click", () => {
    dialog.returnValue = "";
    openModal(dialog, button);
  });
  dialog.addEventListener("close", async () => {
    if (dialog.returnValue !== "yes") return;
    const reply = await send("shutdown", {});
    if (!reply.ok) notice(reply.error);
  });

  function draw() {
    closing.hidden = !mirror.state.window?.closing || !mirror.online;
    closing.togglePopover(!closing.hidden);
  }
  mirror.subscribe(draw);
  draw();
}
