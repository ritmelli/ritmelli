import { notice } from "../../notice.js";
import { counted } from "../counted.js";
import { icon } from "../icons.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const SUPERSEDED = "kernel.superseded";

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/**
 * The alert of YouTube down: an amber capsule of floating glass that says the records of the shelf still play, with Try
 * again, which asks YouTube once more, and a close button. The close keeps it hidden until YouTube is back and down
 * again: while YouTube stays down the state does not change, so a second failure brings no new state. A check that a
 * newer one of the same lane overtakes, such as the one a failed search sends, replies kernel.superseded and says
 * nothing: the newer one sets the state. When it hides with the focus in it, the focus goes to the search pill above it.
 * While its close button sits under its text, in a capsule too narrow for one row, it is marked data-wrapped. The
 * observer of the mark is made before the refraction, since observers of a size run in the order they were made: the
 * refraction then draws its map with the corners the mark gives.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.className = "glass-floating capsule";
  root.setAttribute("role", "status");
  root.innerHTML = `${icon("wifi-off")}<p><strong></strong><span></span></p><button class="retry" type="button"></button>
<button class="close" type="button">${icon("x")}</button>`;
  const [title, line] = /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("p > *"));
  const [retry, close] = root.querySelectorAll("button");
  title.textContent = t("youtube_down.title");
  retry.textContent = t("youtube_down.retry");
  close.setAttribute("aria-label", t("youtube_down.close"));
  new ResizeObserver(() => {
    root.toggleAttribute("data-wrapped", close.offsetTop >= line.offsetTop + line.offsetHeight);
  }).observe(root);
  refract(root, "floating");
  let closed = false;

  function draw() {
    const down = Boolean(mirror.state.library?.youtube_down);
    if (!down) closed = false;
    const held = root.contains(document.activeElement);
    root.hidden = !down || closed;
    if (held && root.hidden) /** @type {HTMLElement | null} */ (document.querySelector("#search .pill"))?.focus();
    const records = mirror.state.library?.shelf.length ?? 0;
    const text = records ? counted(t, records, "youtube_down.records_one", "youtube_down.records") : t("youtube_down.empty");
    if (line.textContent !== text) line.textContent = text;
  }

  retry.addEventListener("click", async () => {
    const reply = await send("check_youtube", {});
    if (!reply.ok && reply.error.key !== SUPERSEDED) notice(reply.error);
  });
  close.addEventListener("click", () => {
    closed = true;
    draw();
  });
  mirror.subscribe(draw);
  draw();
}
