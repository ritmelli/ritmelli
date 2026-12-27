import { notice } from "../../notice.js";
import { said } from "../../texts.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/**
 * A name that other people wrote, set apart so its writing direction does not reach the words around it. The marks of
 * direction inside it go, since one of them can end that.
 * @param {string} name
 */
function apart(name) {
  return `\u2068${name.replace(/\p{Bidi_Control}/gu, "")}\u2069`;
}

/**
 * Only Join accepts. A pointer must press and release on the same part of the same offer, with Join enabled for
 * that answer. A finger lands on what is under it at release, even a slider under a vanished dialog. Its mousedown
 * moves the slider and the focus before the click. Keyboard clicks have no pointer. The title takes focus at first
 * and on a dropped press so a stray Space cannot join. Other mouse buttons can focus a key without a click. Off
 * the keys the middle one scrolls. Dragging selected text would swallow the click that checks the press.
 * The box starts clear for each lookup, outside the form so Enter cannot answer. The dialog grows up as the place
 * arrives. On failure the box and Join leave their room empty, so a press on its way there cannot dismiss the error.
 *
 * Two revisions can hide a failure or withdrawal and start another lookup of the same link. Three can bring its
 * result too. Renew `ask` when a retry could be hidden, also after the offline card. Wait for the revision of an
 * answer before asking again. A late close event can find the next offer already open.
 * @param {HTMLElement} root
 * @param {Tools} tools
 * @param {() => boolean} offlineCard
 * @param {() => HTMLElement | null} queueOpener
 */
export function mount(root, { send, mirror, t }, offlineCard, queueOpener) {
  root.innerHTML = `<dialog class="glass-floating compact" aria-labelledby="offer-title"><div class="roll">
<h2 id="offer-title" tabindex="-1" autofocus></h2><p></p><p></p>
<label><input type="checkbox"><span></span><small></small></label></div>
<form method="dialog" class="choices"><button class="no glass-key"></button><button class="yes glass-key" value="yes"></button></form></dialog>`;
  const dialog = /** @type {HTMLDialogElement} */ (root.querySelector("dialog"));
  const title = /** @type {HTMLElement} */ (root.querySelector("h2"));
  const [what, leaves] = root.querySelectorAll("p");
  const label = /** @type {HTMLElement} */ (root.querySelector("label"));
  const [voice, voiceName, voiceText] = /** @type {[HTMLInputElement, HTMLElement, HTMLElement]} */ ([...label.children]);
  const [no, yes] = root.querySelectorAll("button");
  voiceName.textContent = t("offer.voice");
  voiceText.textContent = t("offer.voice_text");
  yes.textContent = t("offer.join");
  refract(dialog, "floating");
  let ask = { invite: "", until: -1, failed: false, old: false };
  let seen = -1;
  let press = { part: /** @type {Element | null} */ (null), ask };

  /**
   * The part of the dialog a pointer is on: a key that is on, the microphone box with its text, or the dialog itself
   * for all the rest, such as the veil and Join while it is off. Out of the dialog there is none.
   * @param {EventTarget | null} target
   */
  function partAt(target) {
    if (!(target instanceof Element && dialog.contains(target))) return null;
    return target.closest("button:enabled, label, dialog");
  }

  function open() {
    dialog.returnValue = "";
    openModal(dialog, queueOpener());
  }

  function draw() {
    if (offlineCard()) {
      ask.old = true;
      return;
    }
    const { offer, current, voice_ready: voiceReady } = mirror.state.session ?? {};
    if (!offer || mirror.state.window?.closing) {
      ask = { invite: "", until: -1, failed: false, old: false };
      dialog.close();
      return;
    }
    const { invite, by, place, error } = offer;
    const same = invite === ask.invite;
    const failed = Boolean(error);
    if (same && mirror.rev < ask.until) return;
    const gap = mirror.rev - seen;
    seen = mirror.rev;
    const looking = !place && !failed;
    const missed = gap > (looking || ask.failed ? 1 : 2);
    const restarted = looking && !yes.disabled;
    if (error) title.textContent = t("offer.failed");
    else title.textContent = place ? t("offer.title", { by: apart(by ?? ""), place: apart(place) }) : t("offer.looking");
    what.textContent = error ? said(error) : t("offer.what");
    const leaving = failed ? null : current;
    leaves.hidden = !leaving;
    leaves.textContent = leaving ? t("offer.leaves", { place: apart(leaving.place) }) : "";
    const held = document.activeElement;
    if (error && (held === voice || held === yes)) title.focus();
    label.hidden = !voiceReady;
    label.style.visibility = yes.style.visibility = error ? "hidden" : "";
    yes.disabled = !place;
    no.textContent = t(error ? "offer.close" : "offer.not_now");
    const anew = (ask.old && dialog.open) || (ask.failed && !failed) || restarted || missed;
    if (same && ask.until < 0 && !anew) {
      ask.failed = failed;
      return;
    }
    ask = { invite, until: -1, failed, old: false };
    voice.checked = false;
    if (dialog.open) {
      title.focus();
      title.scrollIntoView();
      return;
    }
    dialog.style.removeProperty("--below");
    open();
    dialog.style.setProperty("--below", `max(19px, 50dvh - ${dialog.offsetHeight / 2}px)`);
  }

  dialog.addEventListener("close", async () => {
    if (!ask.invite || dialog.open) return;
    const mine = ask;
    const reply = dialog.returnValue
      ? await send("accept_session", { invite: mine.invite, voice: voice.checked })
      : await send("decline_session", {});
    mine.until = reply.ok ? reply.rev : -1;
    if (!reply.ok) notice(reply.error);
    if (!reply.ok && ask === mine) {
      ask = { ...mine };
      if (offlineCard()) ask.invite = "";
      else open();
    }
    draw();
  });
  dialog.addEventListener("dragstart", (event) => event.preventDefault());
  addEventListener("pointerdown", (event) => {
    press = { part: partAt(event.target), ask };
  }, true);
  for (const type of /** @type {const} */ (["mousedown", "click"])) {
    addEventListener(type, (event) => {
      const part = partAt(event.target);
      const typed = event instanceof PointerEvent && !event.pointerType;
      const otherOnKey = event.button > 0 && [no, yes, voice].some((key) => key === event.target);
      if (typed || (part === press.part && (!part || (!otherOnKey && ask === press.ask)))) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      if (dialog.open) title.focus({ preventScroll: true });
    }, true);
  }
  mirror.subscribe(draw);
  draw();
}
