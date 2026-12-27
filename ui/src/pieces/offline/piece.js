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
  return ["offline.phone.title", phoneKey()];
}

/**
 * The card of the app out of reach: a modal dialog that only the app coming back closes, not Escape, so the page under
 * it stays inert and Tab reaches no control under it. It keeps Escape from the browser, which would close a dialog under
 * it that opened with no click or key since, such as the welcome, and holds the back button, which would close any.
 * An offer under it stays out of reach until the first new state, since the connection comes back before that state.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { mirror, t }) {
  const scrolls = mirror.role === "pc" ? "scrolls" : "";
  root.innerHTML = `<dialog class="glass-floating compact ${scrolls}" role="alertdialog" closedby="none"
    aria-labelledby="offline-title" aria-describedby="offline-text"><h2 id="offline-title" tabindex="-1" autofocus></h2>
    <div class="scroll"><p id="offline-text"></p><p class="retrying"></p></div></dialog>`;
  const dialog = /** @type {HTMLDialogElement} */ (root.querySelector("dialog"));
  const box = /** @type {HTMLElement} */ (root.querySelector(".scroll"));
  const [title, text, retrying] = root.querySelectorAll("h2, p");
  retrying.textContent = t("offline.retrying");
  dialog.addEventListener("cancel", (event) => event.preventDefault());
  addEventListener("keydown", (event) => {
    if (event.key === "Escape" && dialog.open) event.preventDefault();
  }, true);
  holdBack(() => dialog.open);
  refract(dialog, "floating");
  new ResizeObserver(() => box.toggleAttribute("data-overflows", box.scrollHeight > box.clientHeight)).observe(box);

  let stale = /** @type {Tools["mirror"]["state"] | null} */ (null);
  function draw() {
    const [heading, body] = keys(mirror);
    title.textContent = t(heading);
    text.replaceChildren(...bolded(t(body, { folder: LOGS })));
    if (!mirror.online && mirror.state.session?.offer) stale = mirror.state;
    if (mirror.online && mirror.state !== stale) {
      stale = null;
      dialog.close();
    } else if (!dialog.open) dialog.showModal();
  }

  mirror.subscribe(draw);
  addEventListener("online", draw);
  addEventListener("offline", draw);
  browser.connection?.addEventListener("change", draw);
  draw();
  return () => dialog.open;
}
