import { notice } from "../../notice.js";
import { said } from "../../texts.js";
import { blockedPress, openModal } from "../overlay.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/** Isolate names after stripping marks that could end the isolation. @param {string} name */
function apart(name) {
  return `\u2068${name.replace(/\p{Bidi_Control}/gu, "")}\u2069`;
}

/**
 * Only Join accepts. A captured touch can click where it began even after it lifts over another key. Check both
 * ends on the same offer. The mouse events of a tap follow pointerup. Guard mousedown too, before focus moves
 * or a slider under a vanished dialog changes. A dropped press returns focus to the title so Space cannot join.
 * Keep the box outside the form and leave its space and Join's empty on failure.
 * Two revisions can hide a withdrawal or failure and start another lookup. Three can bring its result too, or
 * two if the failure was already shown. A gap that can hide a retry or the offline card resets an open offer.
 * A closed one remembers the gap until the reply. A late close event can find the next offer already open.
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

  const partAt = (/** @type {EventTarget | null} */ target) =>
    target instanceof Element && dialog.contains(target) ? target.closest("button:enabled, label, dialog") : null;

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
    if (gap > (looking || ask.failed ? 1 : 2)) ask.old = true;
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
    const anew = (ask.old && dialog.open) || (ask.failed && !failed);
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
  /** @type {Map<number, {part: Element | null, ask: typeof ask, released?: boolean}>} */
  const presses = new Map();
  let last = -1;
  addEventListener("pointerdown", (event) => {
    for (const [id, press] of presses) if (press.released !== undefined) presses.delete(id);
    last = event.pointerId;
    presses.set(last, { part: partAt(event.target), ask });
  }, true);
  for (const type of /** @type {const} */ (["pointerup", "pointercancel", "mousedown", "click"])) {
    addEventListener(type, (event) => {
      if (event instanceof PointerEvent && !event.pointerType) return;
      const id = event instanceof PointerEvent ? event.pointerId : last;
      const press = presses.get(id);
      const forwards = press?.part === label && event.target !== voice;
      if (type === "pointercancel" || (type === "click" && !forwards)) presses.delete(id);
      const part = partAt(type === "pointerup" ? document.elementFromPoint(event.clientX, event.clientY) : event.target);
      const same = press && part === press.part && ask === press.ask;
      if (type === "pointerup" && press) {
        last = id;
        press.released = same;
      }
      if (!part && !press?.part) return;
      if (type === "mousedown" || type === "click") {
        const otherOnKey = event.button > 0 && [no, yes, voice].some((key) => key === event.target);
        if (same && !otherOnKey && !blockedPress(event) && (press.released ?? type === "mousedown")) return;
        event.preventDefault();
        event.stopImmediatePropagation();
      } else if (press?.released) return;
      if (dialog.open) title.focus({ preventScroll: true });
    }, true);
  }
  mirror.subscribe(draw);
  draw();
}
