import { told } from "../../notice.js";
import { said } from "../../texts.js";
import { apart } from "../apart.js";
import { icon } from "../icons.js";
import { leaves } from "../overlay.js";
import { refract } from "../refraction.js";
import { seen } from "../seen.js";

/** @import { SessionCurrent } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/**
 * The alert of a session: its place, whether it is on and End, on the desk and on the phone. While it is on, it says
 * how the voice gets there, since with no microphone sent the voice still goes in the call, with the music, or what
 * stops the microphone the person chose to send; the phone says only that, the first in a shorter text. For a role that
 * may send session_voice, a key sends the microphone without the music where this version can, and the key that stops
 * it shows as long as it goes. A session that ended by itself leaves the reason, for the roles that see it, until the
 * person closes it or the state drops it.
 *
 * A click of a mouse, a pen or a finger counts only when its press began on the same key: the alert can come, change or
 * leave between the two, and the click of a finger lands on what is under it by then. One that does not count gives the
 * focus back to what had it before the press, since the browser moves it to what the finger left. The second click of a
 * double click on End or on the close button acts on nothing that moved up there. When the key with the focus leaves,
 * the focus goes to the other key of the alert, or with the alert gone to the search pill, or on the phone to the first
 * button under it. It leaves the alert too when another session takes the place of the one it was on, as after Join in
 * the dialog of an offer, so a key typed next answers nothing for the new one.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.className = "glass-floating";
  root.innerHTML = `<p role="status"><strong></strong><span></span></p><div class="keys">
<button class="mic" type="button"></button><button class="end" type="button"></button>
<button class="close" type="button">${icon("x")}</button></div>`;
  const [title, line] = /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("p > *"));
  const [mic, end, close] = root.querySelectorAll("button");
  end.textContent = t("session.end");
  close.setAttribute("aria-label", t("session.close"));
  refract(root, "floating");
  const phone = mirror.role === "phone";
  let closed = false;
  /** @type {SessionCurrent | null | undefined} */
  let last;
  let press = { key: /** @type {Element | null} */ (null), focus: /** @type {Element | null} */ (null) };

  /** @param {EventTarget | null} target */
  const keyAt = (target) => (target instanceof Element && root.contains(target) ? target.closest("button") : null);

  /**
   * @param {HTMLElement} element
   * @param {string} text
   */
  function write(element, text) {
    if (element.textContent !== text) element.textContent = text;
  }

  /** @param {SessionCurrent} current */
  function voiceLine({ voice, voice_blocked: blocked }) {
    if (mirror.state.voice?.muted) return t("session.muted");
    if (!voice) return t(phone ? "session.call_voice_short" : "session.call_voice");
    return blocked ? said(blocked) : t("session.voice");
  }

  /** @param {SessionCurrent} current */
  function stateLine(current) {
    if (current.status !== "on") return t(`session.${current.status}`);
    return phone ? voiceLine(current) : `${t("session.music")} ${voiceLine(current)}`;
  }

  function draw() {
    const { current, ended, voice_ready: voiceReady } = mirror.state.session ?? {};
    if (!ended) closed = false;
    const connects = current?.status === "connecting" && last?.status !== "connecting";
    const begins = Boolean(current) && (connects || current?.place !== last?.place);
    last = current;
    const held = document.activeElement;
    const showed = !root.hidden;
    root.hidden = !current && (!ended || closed);
    if (showed && root.hidden) leaves();
    mic.hidden = !current || !mirror.caps.includes("session_voice") || !(voiceReady || current.voice);
    end.hidden = !current;
    close.hidden = Boolean(current);
    if (current) {
      write(title, t("session.title", { place: apart(current.place) }));
      write(line, stateLine(current));
      write(mic, t(current.voice ? "session.stop_voice" : "session.send_voice"));
    } else if (ended) {
      write(title, t("session.over"));
      write(line, said({ ...ended, params: { ...ended.params, name: apart(`${ended.params.name}`) } }));
    }
    if (!held || !root.contains(held) || (seen(held) && !begins)) return;
    const near = [...document.querySelectorAll("#search .pill, #session ~ * button")].find(seen);
    const next = root.hidden || begins ? near : current ? end : close;
    /** @type {HTMLElement | undefined} */ (next)?.focus({ preventScroll: true });
  }

  addEventListener("pointerdown", (event) => {
    press = { key: keyAt(event.target), focus: document.activeElement };
  }, true);
  addEventListener("click", (event) => {
    if (!event.pointerType || keyAt(event.target) === press.key) return;
    event.stopImmediatePropagation();
    if (press.focus === document.body) /** @type {HTMLElement | null} */ (document.activeElement)?.blur();
    else /** @type {HTMLElement | null} */ (press.focus)?.focus({ preventScroll: true });
  }, true);
  mic.addEventListener("click", () => told(send("session_voice", { on: !mirror.state.session?.current?.voice })));
  end.addEventListener("click", () => told(send("end_session", {})));
  close.addEventListener("click", () => {
    closed = true;
    draw();
  });
  mirror.subscribe(draw);
  draw();
}
