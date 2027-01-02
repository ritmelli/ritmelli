import { told } from "../../notice.js";
import { said } from "../../texts.js";
import { apart } from "../apart.js";
import { icon } from "../icons.js";
import { refract } from "../refraction.js";
import { moved } from "../second_press.js";
import { seen } from "../seen.js";
import { guardTaps } from "../taps.js";

/** @import { SessionCurrent } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
document.head.append(Object.assign(sheet, { href: new URL("piece.css", import.meta.url).href }));

/**
 * The alert of a session: its place, how it goes and End, on the desk and on the phone. While it is on, it says how the
 * voice gets there, since with no microphone sent the voice still goes in the call, with the music; the phone says only
 * that, in a shorter text. For a role that may send session_voice, a key sends the microphone where this version can,
 * and stops it as long as it goes. A session that ended by itself leaves the reason, for the roles that see it, until
 * the person closes it or the state drops it. A click or a tap leaves the focus where it was. When the key that a Tab
 * gave the focus leaves, the focus goes to the search pill of the desk, or to the close button when that one comes:
 * never to End, where a second Enter would end the session. A press on a key of the alert can move what sits under it,
 * so the second tap of a finger does nothing and a held key acts once. A tap that began elsewhere before the alert came
 * presses no key of it. While the state is old, the line under the place keeps its room and shows nothing: the voice may
 * have been muted or given back meanwhile.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.className = "glass-floating";
  root.innerHTML = `<p role="status"><strong></strong><span></span></p><div class="keys">
<button class="mic" type="button"></button><button class="end" type="button">${t("session.end")}</button>
<button class="close" type="button" aria-label="${t("session.close")}">${icon("x")}</button></div>`;
  const [title, line] = /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("p > *"));
  const [mic, end, close] = root.querySelectorAll("button");
  refract(root, "floating");
  guardTaps(root, "id");
  let closed = false;

  /** @type {(element: HTMLElement, text: string) => void} */
  const write = (element, text) => {
    if (element.textContent !== text) element.textContent = text;
  };

  /** @param {SessionCurrent} current */
  function going({ status, voice }) {
    if (status !== "on") return t(`session.${status}`);
    const phone = mirror.role === "phone";
    const call = phone ? "session.call_voice_short" : "session.call_voice";
    const how = t(mirror.state.voice?.muted ? "session.muted" : voice ? "session.voice" : call);
    return phone ? how : `${t("session.music")} ${how}`;
  }

  function draw() {
    const { current, ended, voice_ready: ready } = mirror.state.session ?? {};
    if (!ended) closed = false;
    const held = root.contains(document.activeElement) ? document.activeElement : null;
    root.hidden = !current && (!ended || closed);
    mic.hidden = !current || !mirror.caps.includes("session_voice") || !(ready || current.voice);
    end.hidden = !current;
    close.hidden = Boolean(current);
    line.style.visibility = mirror.away || !mirror.current ? "hidden" : "";
    const next = root.hidden || current ? document.querySelector("#search .pill") : close;
    if (held && !seen(held)) /** @type {HTMLElement | null} */ (next)?.focus();
    if (current) {
      write(title, t("session.title", { place: apart(current.place) }));
      write(line, going(current));
      write(mic, t(current.voice ? "session.stop_voice" : "session.send_voice"));
    } else if (ended) {
      write(title, t("session.over"));
      write(line, said({ ...ended, params: { ...ended.params, name: apart(`${ended.params.name}`) } }));
    }
  }

  root.addEventListener("mousedown", (event) => event.preventDefault());
  mic.addEventListener("click", () => {
    moved();
    told(send("session_voice", { on: !mirror.state.session?.current?.voice }));
  });
  end.addEventListener("click", () => {
    moved();
    told(send("end_session", {}));
  });
  close.addEventListener("click", () => {
    moved();
    closed = true;
    draw();
  });
  mirror.subscribe(draw);
  draw();
}
