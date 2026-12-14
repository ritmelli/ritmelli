import { notice } from "../../notice.js";
import { icon } from "../icons.js";
import { askShutdown } from "../shutdown/piece.js";

/** @import { Tools } from "../../main.js" */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/**
 * Draws a window control: the line drawing of its icon, and its name, hidden but for a screen reader and shown again
 * as its tooltip.
 * @param {HTMLButtonElement} button
 * @param {Parameters<typeof icon>[0]} name
 * @param {string} text
 */
function drawn(button, name, text) {
  button.innerHTML = icon(name);
  button.append(Object.assign(document.createElement("span"), { className: "sr", textContent: text }));
  button.title = text;
}

/**
 * The window controls of the app window with no Windows title bar, at its top right: minimize, maximize or restore,
 * and close, which asks before Ritmelli shuts down, as the Shut down button does. Its section is the last of the root
 * of the app, so Tab reaches the three keys after every control of the desk, and the drag region along the top of the
 * window is the first, before every control: there, as on the title bar of Windows, dragging moves the window, a double
 * click maximizes it, and each control still takes its clicks. With the Windows title bar, as with no WebView2 in a
 * browser, neither shows.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const drag = Object.assign(document.createElement("div"), { className: "window-drag" });
  /** @type {HTMLElement} */ (root.parentElement).prepend(drag);
  const [minimize, size, close] = Array.from({ length: 3 }, () => document.createElement("button"));
  drawn(minimize, "minimize", t("window.minimize"));
  drawn(close, "x", t("window.close"));
  close.className = "close";
  root.append(minimize, size, close);

  /** @param {ReturnType<typeof send>} sent */
  async function answered(sent) {
    const reply = await sent;
    if (!reply.ok) notice(reply.error);
  }
  minimize.addEventListener("click", () => answered(send("minimize_window", {})));
  size.addEventListener("click", () => answered(send("maximize_window", { on: !mirror.state.window?.maximized })));
  close.addEventListener("click", askShutdown);

  function draw() {
    const chromeless = Boolean(mirror.state.window?.chromeless);
    const maximized = Boolean(mirror.state.window?.maximized);
    root.hidden = !chromeless;
    drag.hidden = !chromeless;
    root.toggleAttribute("data-maximized", maximized);
    const text = t(maximized ? "window.restore" : "window.maximize");
    if (size.title !== text) drawn(size, maximized ? "restore" : "maximize", text);
  }
  mirror.subscribe(draw);
  draw();
}
