import { notice } from "../../notice.js";
import { said } from "../../texts.js";
import { apart } from "../apart.js";
import { openModal } from "../overlay.js";
import { countOwnPresses } from "../press.js";
import { refract } from "../refraction.js";

/** @import { Tools } from "../../main.js" */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/**
 * The dialog that asks whether to join the session of a link: who invites and to which place, what the people there can
 * do, and Join, off until the place is known. Only Join accepts, with the invite the dialog shows. Not now, Escape, the
 * back button and a click on the veil decline: the link still opens until it expires. A click of a mouse, a pen or a
 * finger counts only when its press began on the same part of the dialog, with the same invite in it and, for Join,
 * with Join on. A press on the dialog does nothing under it once it is gone. As it closes, `refocus` takes what had the
 * focus before it, and whether the person joined.
 * The focus starts on the title, since
 * the window can come forward while the person types. It goes back there when another link takes the dialog, with the
 * text at its top, and when a press does not count: the browser takes it to Join on the press, where a Space would then
 * join. On Join, Not now and the box only the main button counts, since the press of any other one takes the focus too
 * and brings no click. Off them the middle one scrolls the text. No press drags the text that is selected, since the
 * browser sends no click after a drag. The microphone is offered only where it can go without the music, and comes
 * unmarked for each link. Its box is outside the form, where Enter would answer with the first key.
 * The dialog opens in the middle of the window and keeps its bottom there, so what it learns while it is open, such as
 * the place, never puts the box where a key was. When the link fails, the box and Join leave their room empty, so a
 * click on its way to them lands on neither Close nor the veil, and the focus they held goes to the title.
 *
 * `ask` is the last invite the dialog showed, a new object for each one and each time a refusal opens the dialog again,
 * so a press from before that is old. Its `until` is the revision of the state from which that invite asks again: -1
 * until the app replies to the answer, and then the one of the reply, since a state from before it still holds the
 * offer. The browser sends the close event of a dialog a frame later, or only once the page is seen again: by then
 * another offer can have opened the dialog.
 * @param {HTMLElement} root
 * @param {Tools} tools
 * @param {(before: Element | null, joined: boolean) => void} refocus
 */
export function mount(root, { send, mirror, t }, refocus) {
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
  let ask = { invite: "", until: -1 };
  let before = document.activeElement;

  /**
   * The part of the dialog a pointer is on, with the invite in it: a key that is on, the microphone box with its text,
   * or the dialog itself for all the rest, such as the veil and Join while it is off. Out of the dialog there is none.
   * @param {EventTarget | null} target
   */
  function partAt(target) {
    if (!(target instanceof Element && dialog.contains(target))) return [null, null];
    return [target.closest("button:enabled, label, dialog"), ask];
  }

  function open() {
    dialog.returnValue = "";
    before = document.activeElement;
    openModal(dialog, null);
  }

  function draw() {
    const { offer, current, voice_ready: voiceReady } = mirror.state.session ?? {};
    if (!offer) {
      ask = { invite: "", until: -1 };
      dialog.close();
      return;
    }
    const { invite, by, place, error } = offer;
    const same = invite === ask.invite;
    if (same && mirror.rev < ask.until) return;
    const asked = place ? t("offer.title", { by: apart(by ?? ""), place: apart(place) }) : t("offer.looking");
    title.textContent = error ? t("offer.failed") : asked;
    what.textContent = error ? said(error) : t("offer.what");
    leaves.hidden = !current || Boolean(error);
    leaves.textContent = t("offer.leaves", { place: apart(current?.place ?? "") });
    const held = document.activeElement;
    if (error && (held === voice || held === yes)) title.focus();
    label.hidden = !voiceReady;
    label.style.visibility = yes.style.visibility = error ? "hidden" : "";
    yes.disabled = !place;
    no.textContent = t(error ? "offer.close" : "offer.not_now");
    if (same && ask.until < 0) return;
    ask = { invite, until: -1 };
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
    if (dialog.open) return;
    refocus(before, Boolean(dialog.returnValue));
    if (!ask.invite) return;
    const mine = ask;
    const reply = dialog.returnValue
      ? await send("accept_session", { invite: mine.invite, voice: voice.checked })
      : await send("decline_session", {});
    mine.until = reply.ok ? reply.rev : -1;
    if (!reply.ok) notice(reply.error);
    if (!reply.ok && ask === mine) {
      ask = { ...mine };
      open();
    }
    draw();
  });
  dialog.addEventListener("dragstart", (event) => event.preventDefault());
  countOwnPresses(partAt, () => {
    if (dialog.open) title.focus({ preventScroll: true });
  });
  mirror.subscribe(draw);
  draw();
}
