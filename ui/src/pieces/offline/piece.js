import { holdBack } from "../back.js";
import { bolded } from "../bold.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const LOGS = "%LOCALAPPDATA%\\Ritmelli\\logs";
/** @type {Navigator & {connection?: EventTarget & {type?: string}}} */
const browser = navigator;

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

function phoneKey() {
  if (!browser.onLine) return "offline.phone.no_connection";
  return browser.connection?.type === "cellular" ? "offline.phone.mobile_data" : "offline.phone.text";
}

/** @param {Tools["mirror"]} mirror */
function keys(mirror) {
  if (mirror.state.window?.closing) return ["offline.off_title", "offline.off_text"];
  if (mirror.role === "pc") return ["offline.stopped", "offline.down_text"];
  if (mirror.role === "remote") return [`offline.${mirror.outage}.title`, `offline.${mirror.outage}.text`];
  return ["offline.phone.title", phoneKey()];
}

/**
 * The card that says why the page is not live: a modal dialog that only the page live again closes, not Escape, so the
 * page under it stays inert and Tab reaches no control under it. It keeps Escape from the browser, which would close a
 * dialog under it that opened with no click or key since, such as the welcome, and holds the back button, which would
 * close any.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { mirror, t }) {
  root.innerHTML = `<dialog class="glass-floating compact" role="alertdialog" closedby="none" aria-labelledby="offline-title"
    aria-describedby="offline-text"><h2 id="offline-title"></h2><p id="offline-text"></p><p class="retrying"></p></dialog>`;
  const dialog = /** @type {HTMLDialogElement} */ (root.querySelector("dialog"));
  const [title, text, retrying] = root.querySelectorAll("h2, p");
  retrying.textContent = t("offline.retrying");
  dialog.addEventListener("cancel", (event) => event.preventDefault());
  addEventListener("keydown", (event) => {
    if (event.key === "Escape" && dialog.open) event.preventDefault();
  }, true);
  holdBack(() => dialog.open);
  refract(dialog, "floating");

  function draw() {
    if (!mirror.outage) {
      dialog.close();
      return;
    }
    const [heading, body] = keys(mirror);
    title.textContent = t(heading);
    text.replaceChildren(...bolded(t(body, { folder: LOGS })));
    retrying.toggleAttribute("hidden", mirror.outage !== "link");
    if (!dialog.open) dialog.showModal();
  }

  mirror.subscribe(draw);
  addEventListener("online", draw);
  addEventListener("offline", draw);
  browser.connection?.addEventListener("change", draw);
  draw();
}
