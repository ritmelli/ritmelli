import { notice, noticeDone } from "../../notice.js";
import { LINK } from "../link.js";

/** @import { Tools } from "../../main.js" */
/**
 * @typedef {{outcome: "not_found"} | {outcome: "playing_now" | "already_playing", title: string}
 *   | {outcome: "queued" | "already_queued", title: string, position: number}} Requested
 */

const LONGEST = 200;
const ADDRESS = /^https?:\/\//;
const YOUTUBE = /^https?:\/\/(?:(?:www|m|music)\.)?(?:youtube\.com|youtu\.be)\//;
const TOUCH = matchMedia("(pointer: coarse)");

/**
 * A field that asks for a song, by its name or by the link of a YouTube video, and two keys, Add to queue and Play now.
 * Enter is Add to queue, so the easiest gesture does not cut the music other people hear. A text that starts with
 * http:// or https:// goes to the app only when YOUTUBE and LINK both match it, and is refused here otherwise. The keys
 * are off until send gives a reply, and keep the focus. A notice says what the app did. The text leaves the field once
 * the app takes the request, unless the person changed it meanwhile, and stays when the app refuses it or finds no
 * song. On a touch screen the field lets the focus go, which puts away the keyboard and shows the whole page again.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const sheet = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), sheet));
  const prompt = t("request.prompt");
  root.innerHTML = `<form><input maxlength="${LONGEST}" placeholder="${prompt}" aria-label="${prompt}" autocomplete="off" spellcheck="false">
<div class="keys"><button class="later">${t("request.later")}</button>
<button class="now" type="button">${t("request.now")}</button></div></form>`;
  const form = /** @type {HTMLFormElement} */ (root.querySelector("form"));
  const field = /** @type {HTMLInputElement} */ (root.querySelector("input"));
  const [later, now] = root.querySelectorAll("button");

  /** @param {string} key */
  const refuse = (key) => notice({ key, params: {}, text: key });

  /** @param {"queue" | "now"} mode */
  async function ask(mode) {
    if (later.ariaDisabled) return;
    if (TOUCH.matches) field.blur();
    const typed = field.value;
    const text = typed.trim();
    if (ADDRESS.test(text) && !(YOUTUBE.test(text) && LINK.test(text))) {
      refuse("request.only_videos");
      return;
    }
    later.ariaDisabled = now.ariaDisabled = "true";
    const reply = await send("request", { text, mode });
    later.ariaDisabled = now.ariaDisabled = null;
    if (!reply.ok) {
      notice(reply.error);
      return;
    }
    const found = /** @type {Requested} */ (reply.data);
    if (found.outcome === "not_found") {
      refuse("request.not_found");
      return;
    }
    if (field.value === typed) field.value = "";
    noticeDone(t(`request.${found.outcome}`, found));
  }

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    ask("queue");
  });
  now.addEventListener("click", () => ask("now"));
  const draw = () => {
    form.hidden = !mirror.caps.includes("request");
  };
  mirror.subscribe(draw);
  draw();
}
