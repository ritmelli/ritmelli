import { notice } from "../../notice.js";
import { said } from "../../texts.js";
import { apart } from "../apart.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";
import { control } from "../taps.js";

/** @import { Tools } from "../../main.js" */
/** @typedef {{key: string, id: number, invite: string}} Ask */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));


/**
 * The offer of a session: a dialog that opens by itself with the link of one, and asks whether to join. Only Join
 * accepts, and every other way out declines. The focus starts on the title and goes back to it with each press, so a
 * key typed as the window comes forward, or after a press that did not count, answers nothing. A click of a pointer
 * counts only when its press began on the same control while the dialog asked the same thing. It is away while the app
 * shuts down, as the card that says so would lie under it. As the dialog closes, the focus goes back to what had it, but
 * after Join never to a key of the alert of a session, which would now act on the session just joined: it goes to the
 * search pill.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.innerHTML = `<dialog class="glass-floating compact scrolls" aria-labelledby="offer-title"><div class="scroll">
    <h2 id="offer-title" tabindex="-1" aria-live="polite" aria-describedby="offer-says"></h2>
    <div id="offer-says" class="says"><p class="sees">${t("offer.sees")}</p><p class="why"></p></div><p class="ends"></p>
    <label><input type="checkbox">${t("offer.mic")}<small>${t("offer.mic_goes")}</small></label></div>
    <div class="choices"><button class="glass-key no"></button><button class="glass-key yes">${t("offer.join")}</button></div></dialog>`;
  const [dialog] = root.querySelectorAll("dialog");
  const [scroll, title, why, ends, label] = /** @type {NodeListOf<HTMLElement>} */ (dialog.querySelectorAll(".scroll, h2, .why, .ends, label"));
  const [box] = dialog.querySelectorAll("input");
  const [no, yes] = dialog.querySelectorAll("button");
  refract(dialog, "floating");

  /**
   * What the dialog asks now: another object for each lookup, as the lookup fails and each time the dialog opens.
   * @type {Ask | null}
   */
  let ask = null;
  /** @type {{ask: Ask | null, on: Element | null}} */
  let press = { ask, on: null };
  /** @type {number | null} */
  let answered = null;
  /**
   * The state from before the app went out of reach: what it asks may be gone.
   * @type {Tools["mirror"]["state"] | null}
   */
  let old = null;

  /** @param {boolean} join */
  async function answer(join) {
    if (!ask) return;
    const { id, invite } = ask;
    const voice = box.checked;
    ask = null;
    answered = id;
    dialog.close();
    const held = join && document.activeElement?.closest("#session");
    if (held) /** @type {HTMLElement | null} */ (document.querySelector("#search .pill"))?.focus();
    const reply = await (join ? send("accept_session", { invite, voice, lookup_id: id }) : send("decline_session", { lookup_id: id }));
    if (reply.ok || answered !== id) return;
    answered = null;
    notice(reply.error);
    draw();
  }

  function draw() {
    if (!mirror.online) old = mirror.state;
    const { offer, current, voice_ready: ready } = mirror.state.session ?? {};
    if (!offer || offer.lookup_id === answered || mirror.state === old || mirror.state.window?.closing) {
      ask = null;
      dialog.close();
      return;
    }
    const { lookup_id: id, invite, place, by, error } = offer;
    const heading = error ? t("offer.failed") : place ? t("offer.title", { by: apart(by), place: apart(place) }) : t("offer.looking");
    if (title.textContent !== heading) title.textContent = heading;
    why.textContent = error ? said(error) : "";
    ends.textContent = current ? t("offer.ends", { place: apart(current.place) }) : "";
    ends.hidden = !current;
    if (!ready && document.activeElement === box) title.focus({ preventScroll: true });
    label.hidden = !ready;
    no.textContent = t(error ? "offer.close" : "offer.not_now");
    yes.disabled = !place;
    dialog.toggleAttribute("data-failed", Boolean(error));
    const key = `${id} ${error?.key}`;
    if (!ready || ask?.key !== key) box.checked = false;
    if (ask?.key === key) return;
    ask = { key, id, invite };
    if (!dialog.open) openModal(dialog, null);
    scroll.scrollTop = 0;
    title.focus({ preventScroll: true });
  }

  no.addEventListener("click", () => answer(false));
  yes.addEventListener("click", () => answer(true));
  dialog.addEventListener("close", () => {
    if (!dialog.open) answer(false);
  });
  dialog.addEventListener("pointerdown", (event) => {
    // The target can be a key near the finger, such as Not now for one on the edge of Join while it is off.
    press = { ask, on: control(document.elementFromPoint(event.clientX, event.clientY)) };
    title.focus({ preventScroll: true });
  });
  dialog.addEventListener("mousedown", (event) => event.preventDefault());
  // The browser gives the focus to the box after a click on its text.
  label.addEventListener("click", (event) => {
    if (event.target === box) return;
    event.preventDefault();
    box.click();
  });
  // A finger that lifts once the offer is gone would click what lies under it, and one that lifts a little past its key
  // still clicks that key.
  dialog.addEventListener("touchend", (event) => {
    const [{ clientX, clientY }] = event.changedTouches;
    const end = control(document.elementFromPoint(clientX, clientY));
    if (press.ask !== ask || (end && end !== press.on)) event.preventDefault();
  });
  dialog.addEventListener("click", (event) => {
    if (!event.detail || (press.ask === ask && press.on === control(event.target))) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }, true);
  mirror.subscribe(draw);
  draw();
}
