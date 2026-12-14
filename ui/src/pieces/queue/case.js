import { whole } from "../cover.js";
import { pressUnderFinger } from "../press.js";

/** @import { Tools } from "../../main.js" */

const ARROW = `<svg viewBox="0 0 5 3" width="10" height="6" shape-rendering="crispEdges" aria-hidden="true">
<path fill="currentColor" d="M0 0h5v1h-5zM1 1h3v1h-3zM2 2h1v1h-1z"/></svg>`;

/**
 * Puts the queue of the phone in the record case of v0.7.0: shut, it shows the next record, and its key opens and shuts
 * it; the list of a shut case takes no touch and no focus. Each record knows its place, so it stands against the wall
 * of the box. Covers take the full, band-cropped YouTube picture.
 * @param {HTMLElement} root
 * @param {Pick<Tools, "t">} tools
 */
export function encase(root, { t }) {
  const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
  sheet.href = new URL("case.css", import.meta.url).href;
  document.head.append(sheet);
  const header = /** @type {HTMLElement} */ (root.querySelector("header"));
  const clear = /** @type {HTMLElement} */ (header.querySelector(".clear"));
  const list = /** @type {HTMLOListElement} */ (root.querySelector("ol"));
  const autoplay = root.querySelector(".autoplay");
  const box = Object.assign(document.createElement("div"), { className: "case" });
  const lid = Object.assign(document.createElement("button"), { type: "button", className: "lid", innerHTML: ARROW });
  const front = Object.assign(document.createElement("span"), { className: "front" });
  front.setAttribute("aria-hidden", "true");
  header.append(lid);
  header.before(box);
  box.append(header, list, front);
  box.style.setProperty("--next", JSON.stringify(t("queue.next")));
  let open = false;
  const show = (/** @type {boolean} */ on) => {
    open = on;
    box.classList.toggle("open", on);
    lid.setAttribute("aria-expanded", String(on));
    lid.title = t(on ? "queue.close_list" : "queue.open_list");
    lid.setAttribute("aria-label", lid.title);
    list.inert = !on;
  };
  const place = () => {
    box.style.setProperty("--n", String(list.children.length));
    list.querySelectorAll("li").forEach((li, at) => li.style.setProperty("--i", String(at)));
  };
  new MutationObserver(() => {
    place();
    if (!list.children.length && box.contains(document.activeElement) && autoplay instanceof HTMLElement) autoplay.focus();
    list.querySelectorAll("img").forEach(whole);
  }).observe(list, { childList: true });
  root.setAttribute("data-cased", "");
  clear.textContent = t("queue.clear_short");
  clear.title = t("queue.clear");
  clear.setAttribute("aria-label", clear.title);
  place();
  show(false);
  list.querySelectorAll("img").forEach(whole);
  lid.addEventListener("click", () => show(!open));
  pressUnderFinger(root, ".lid");
}
