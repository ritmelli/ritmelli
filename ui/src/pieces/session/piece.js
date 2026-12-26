import { told } from "../../notice.js";
import { said } from "../../texts.js";
import { apart } from "../apart.js";
import { icon } from "../icons.js";
import { leaves } from "../overlay.js";
import { countOwnPresses } from "../press.js";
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
 * A click of a mouse, a pen or a finger counts only when its press began on the same part: a key of the alert, the rest
 * of it, or none of it. One that does not count gives the focus back to what had it before the press. The second click
 * of a double click on End or on the close button acts on nothing that moved up there. When the key with the focus
 * leaves, the focus goes to the key in its place, or with the alert gone to what `near` finds.
 * @param {HTMLElement} root
 * @param {Tools} tools
 * @param {() => HTMLElement | undefined} near
 */
export function mount(root, { send, mirror, t }, near) {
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

  /**
   * Moves the focus on from `held`, which has it or had it before a dialog, when that is a key of the alert that left,
   * or any key of it after Join in the dialog of an offer: a key typed next then answers nothing for the new session.
   * @param {Element | null} held
   * @param {boolean} [joined]
   */
  function refocus(held, joined = false) {
    if (!held || !root.contains(held) || (seen(held) && !joined)) return;
    const next = root.hidden || joined ? near() : end.hidden ? close : end;
    next?.focus({ preventScroll: true });
  }

  function draw() {
    const { current, ended, voice_ready: voiceReady } = mirror.state.session ?? {};
    const held = document.activeElement;
    if (!ended) closed = false;
    root.hidden = !current && (!ended || closed);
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
    refocus(held);
  }

  countOwnPresses((target) => [target instanceof Element && root.contains(target) && target.closest("button")], (focus) => {
    if (focus === document.body) /** @type {HTMLElement | null} */ (document.activeElement)?.blur();
    else /** @type {HTMLElement | null} */ (focus)?.focus({ preventScroll: true });
  });
  mic.addEventListener("click", () => told(send("session_voice", { on: !mirror.state.session?.current?.voice })));
  end.addEventListener("click", () => {
    leaves();
    told(send("end_session", {}));
  });
  close.addEventListener("click", () => {
    leaves();
    closed = true;
    draw();
  });
  mirror.subscribe(draw);
  draw();
  return { refocus };
}
