import { notice } from "../../notice.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const POWER = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" aria-hidden="true"><path d="M12 3v8"/><path d="M6.6 6.6a7.5 7.5 0 1 0 10.8 0"/></svg>`;
const dialog = Object.assign(document.createElement("dialog"), { className: "glass-floating compact" });
dialog.setAttribute("aria-labelledby", "shutdown-title");

/**
 * Asks before Ritmelli shuts down: a dialog of glass opens, and only its Shut down button sends the shutdown. As the
 * dialog closes, the focus goes back to the control that had it when the dialog opened, such as the button that asked.
 */
export function askShutdown() {
  dialog.returnValue = "";
  openModal(dialog, /** @type {HTMLElement | null} */ (document.activeElement));
}

/**
 * The button that asks before Ritmelli shuts down, and the card that says Ritmelli is off while it shuts down and still
 * answers the page: a dialog that Escape does not close, so the page under it stays inert until the app is gone and the
 * card of the app out of reach takes its place. The button hides in the app window with no Windows title bar, whose
 * close key asks the same; in a browser, with no WebView2, it is the only way to shut Ritmelli down from the page.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const style = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), style));
  const button = Object.assign(document.createElement("button"), { title: t("shutdown.hint"), innerHTML: POWER });
  button.append(Object.assign(document.createElement("span"), { textContent: t("shutdown.button") }));
  const title = Object.assign(document.createElement("h2"), { id: "shutdown-title", textContent: t("shutdown.title") });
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
  dialog.append(form);
  const off = Object.assign(document.createElement("h2"), { id: "shutdown-off", textContent: t("shutdown.off") });
  const offText = Object.assign(document.createElement("p"), {
    id: "shutdown-off-text",
    textContent: t("shutdown.off_text"),
  });
  const closing = Object.assign(document.createElement("dialog"), { className: "glass-floating compact" });
  closing.setAttribute("aria-labelledby", off.id);
  closing.setAttribute("aria-describedby", offText.id);
  closing.setAttribute("role", "alertdialog");
  closing.setAttribute("closedby", "none");
  closing.append(off, offText);
  root.append(button, dialog, closing);
  refract(dialog, "floating");
  refract(closing, "floating");

  button.addEventListener("click", askShutdown);
  dialog.addEventListener("close", async () => {
    if (dialog.returnValue !== "yes") return;
    const reply = await send("shutdown", {});
    if (!reply.ok) notice(reply.error);
  });

  function draw() {
    button.hidden = Boolean(mirror.state.window?.chromeless);
    if (!mirror.state.window?.closing || !mirror.online) closing.close();
    else closing.showModal();
  }
  mirror.subscribe(draw);
  draw();
}
