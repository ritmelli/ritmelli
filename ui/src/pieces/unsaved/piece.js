import { icon } from "../icons.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const SETTINGS_FILE = "library/settings.json";
const SHELF_FILE = "library/shelf.json";

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/**
 * The alert of changes not saved: one for all of them, there while a file is behind, with nothing that closes it. Its
 * line names, for each file behind, a change that saves it: a save writes the whole file, and doing the lost change
 * again may send nothing, as a rename to the name on the page does.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { mirror, t }) {
  root.className = "glass-floating";
  root.setAttribute("role", "status");
  root.innerHTML = `${icon("warning")}<p><strong></strong><span></span></p>`;
  const [title, line] = root.querySelectorAll("p > *");
  title.textContent = t("unsaved.title");
  refract(root, "floating");

  function draw() {
    const files = mirror.state.library?.unsaved ?? [];
    const [settings, shelf] = [SETTINGS_FILE, SHELF_FILE].map((file) => files.includes(file));
    const text = t(settings && shelf ? "unsaved.both" : shelf ? "unsaved.shelf" : "unsaved.settings");
    if (line.textContent !== text) line.textContent = text;
    root.hidden = !files.length;
  }

  mirror.subscribe(draw);
  draw();
}
