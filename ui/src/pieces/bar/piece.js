import { notice, noticeDone } from "../../notice.js";
import { cover } from "../cover.js";
import { icon } from "../icons.js";
import { pressUnderFinger } from "../press.js";

/** @import { State } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const TICK_MS = 500;
const PLAY = '<path d="M7 4.5v15l12.5-7.5z"/>';
const PAUSE = '<rect x="6" y="5" width="4.2" height="14" rx="1"/><rect x="13.8" y="5" width="4.2" height="14" rx="1"/>';
const SHAPE = `<button class="open" type="button"></button>
<span class="disc" aria-hidden="true"><span class="turn"><span class="label"></span></span></span>
<span class="title" aria-hidden="true"></span>
<span class="sub" aria-hidden="true"></span>
<button class="effect" type="button" hidden><span></span><svg viewBox="0 0 8 8" shape-rendering="crispEdges"
aria-hidden="true"><path fill="currentColor" d="M0 0h2v1h-2zM6 0h2v1h-2zM0 1h3v1h-3zM5 1h3v1h-3zM1 2h6v1h-6zM2 3h4v2h-4zM1
5h6v1h-6zM0 6h3v1h-3zM5 6h3v1h-3zM0 7h2v1h-2zM6 7h2v1h-2z"/></svg></button>
<button class="mute" type="button"></button>
<button class="play" type="button"><svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"></svg></button>
<span class="progress" aria-hidden="true"><span></span></span>`;

const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("piece.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/** @param {State["playback"]} playback */
function busy(playback) {
  return playback?.status === "playing" || playback?.status === "loading";
}

/** @param {Promise<Reply>} sent */
async function told(sent, done = "") {
  const reply = await sent;
  if (!reply.ok) notice(reply.error);
  else if (done) noticeDone(done);
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.innerHTML = SHAPE;
  /** @param {string} selector */
  const pick = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [open, label, title, sub, mute, progress, effect, effectName] =
    [".open", ".label", ".title", ".sub", ".mute", ".progress span", ".effect", ".effect span"].map(pick);
  const play = /** @type {HTMLButtonElement} */ (pick(".play"));
  const playDrawing = /** @type {SVGElement} */ (play.firstElementChild);
  let mark = "";
  let since = 0;
  let covered = "";
  let ticking = 0;
  mute.setAttribute("aria-label", t("bar.mute"));

  function drawTime() {
    const playback = mirror.state.playback;
    const duration = playback?.track?.duration ?? 0;
    const ran = playback?.status === "playing" ? (performance.now() - since) / 1000 : 0;
    const at = (playback?.anchor?.seconds ?? 0) + ran;
    const shown = playback?.repeat ? at % duration : Math.min(at, duration);
    progress.style.setProperty("--played", duration ? String(shown / duration) : "0");
  }

  function draw() {
    const { playback, library, voice, queue } = mirror.state;
    const track = playback?.track;
    const status = playback?.status;
    const over = Boolean(playback?.on_top.length);
    const failed = playback?.error && status !== "playing";
    title.textContent = track?.title ?? t("bar.empty");
    sub.textContent = failed ? t("bar.failed")
      : !track ? t(library?.shelf.length ? "bar.hint" : "bar.hint_empty")
      : track.channel || t("bar.no_channel");
    open.setAttribute("aria-label", `${t("bar.open")}: ${title.textContent}, ${sub.textContent}`);
    const shown = JSON.stringify([track?.ref, track?.title, track?.thumb]);
    if (shown !== covered) {
      covered = shown;
      label.replaceChildren(...(track ? [cover(track, true)] : []));
    }
    const pressed = String(Boolean(voice?.muted));
    if (mute.getAttribute("aria-pressed") !== pressed) mute.innerHTML = icon(voice?.muted ? "mic-off" : "mic");
    mute.setAttribute("aria-pressed", pressed);
    mute.title = t(voice?.muted ? "bar.muted_tap" : "bar.mute");
    const on = voice?.effect ?? "none";
    effectName.textContent = t(`effect.${on}.name`).replaceAll("\u00AD", "");
    effect.setAttribute("aria-label", t("bar.effect_on", { name: effectName.textContent }));
    effect.hidden = on === "none";
    sub.hidden = !effect.hidden;
    const word = busy(playback) || over ? "bar.pause"
      : status === "paused" ? "bar.resume" : status === "ended" ? "bar.again" : "bar.play";
    play.disabled = !track && !over && !queue?.history.length;
    play.title = t(word);
    root.toggleAttribute("data-pausing", word === "bar.pause");
    root.toggleAttribute("data-turning", busy(playback));
    playDrawing.innerHTML = word === "bar.pause" ? PAUSE : PLAY;
    const anchored = `${status} ${playback?.anchor?.frame} ${playback?.anchor?.seconds}`;
    if (anchored !== mark) {
      mark = anchored;
      since = performance.now();
    }
    clearInterval(ticking);
    ticking = status === "playing" && track?.duration ? setInterval(drawTime, TICK_MS) : 0;
    drawTime();
  }

  mute.addEventListener("click", () => {
    const on = !mirror.state.voice?.muted;
    told(send("mute", { on }), t(on ? "bar.muted_notice" : "bar.back_notice"));
  });
  effect.addEventListener("click", () => told(send("voice_effect", { id: "none" })));
  play.addEventListener("click", () => {
    const playback = mirror.state.playback;
    told(playback?.on_top.length && !busy(playback) ? send("pause", {}) : send("toggle", {}));
  });
  pressUnderFinger(root, "button");
  mirror.subscribe(draw);
  draw();
}
