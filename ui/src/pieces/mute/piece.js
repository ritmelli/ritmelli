import { notice, noticeDone } from "../../notice.js";
import { icon } from "../icons.js";
import { refract } from "../refraction.js";
import "../sheen.js";

/** @import { Tools } from "../../main.js" */

/**
 * Mute voice: a pill of glass that takes the voice out of the game and gives it back. It is neutral while the voice is
 * open and ruby while it is muted, so a glance during a game tells which, and a notice says what the click did.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const style = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), style));
  const button = Object.assign(document.createElement("button"), { type: "button", className: "glass-pill sheen" });
  const drawing = document.createElement("span");
  const label = document.createElement("span");
  button.append(drawing, label);
  root.append(button);
  refract(button, "pill");
  function draw() {
    const muted = Boolean(mirror.state.voice?.muted);
    if (button.getAttribute("aria-pressed") !== String(muted)) drawing.innerHTML = icon(muted ? "mic-off" : "mic");
    button.setAttribute("aria-pressed", String(muted));
    button.title = t(muted ? "mute.muted_hint" : "mute.button");
    label.textContent = t(muted ? "mute.muted" : "mute.button");
  }
  button.addEventListener("click", async () => {
    const on = !mirror.state.voice?.muted;
    const reply = await send("mute", { on });
    if (!reply.ok) notice(reply.error);
    else noticeDone(t(on ? "mute.muted_notice" : "mute.back_notice"));
  });
  mirror.subscribe(draw);
  draw();
}
