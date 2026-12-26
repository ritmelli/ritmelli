import { told } from "../../notice.js";
import { cover } from "../cover.js";
import { deckStatus } from "../deck/air.js";
import { icon } from "../icons.js";
import { playKey } from "../play.js";
import { pressUnderFinger } from "../press.js";
import { tempoText } from "../tempo.js";
import { splitTrack } from "../title.js";

/** @import { State } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const TICK_MS = 500;
const SHAPE = `<button class="open" type="button"></button>
<span class="art" aria-hidden="true"></span>
<span class="title" aria-hidden="true"></span>
<span class="sub" aria-hidden="true"><span></span><span class="bpm"></span></span>
<button class="play" type="button">${icon("play")}${icon("pause")}</button>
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

/**
 * The mini header of the phone, pinned on top of the panes as the approved prototype draws it: the cover of the track
 * on the deck, its song over its artist and its tempo, play or pause, and a thin bar of how far it played. It names the
 * song and the artist as the player does, and a long artist gives up its end before the tempo does. A tap anywhere on
 * it but on play or pause opens the player, which the layout does on a click of its open button. The clock of the bar
 * runs only while the track plays and the mini header shows on a page in sight, and it starts again as the page or the
 * mini header comes back into view.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.innerHTML = SHAPE;
  /** @param {string} selector */
  const pick = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [open, art, title, by, tempo, progress] =
    [".open", ".art", ".title", ".sub > span", ".bpm", ".progress span"].map(pick);
  const play = /** @type {HTMLButtonElement} */ (pick(".play"));
  let mark = "";
  let since = 0;
  let covered = "";
  let ticking = 0;

  function drawTime() {
    const playback = mirror.state.playback;
    const duration = playback?.track?.duration ?? 0;
    const ran = deckStatus(mirror) === "playing" ? (performance.now() - since) / 1000 : 0;
    const at = (playback?.anchor?.seconds ?? 0) + ran;
    const shown = playback?.repeat ? at % duration : Math.min(at, duration);
    progress.style.setProperty("--played", duration ? String(shown / duration) : "0");
  }

  function time() {
    const playback = mirror.state.playback;
    const shows = root.getClientRects().length > 0;
    const runs = deckStatus(mirror) === "playing" && playback?.track?.duration && !document.hidden && shows;
    clearInterval(ticking);
    ticking = runs ? setInterval(drawTime, TICK_MS) : 0;
    drawTime();
  }

  function draw() {
    const { playback, library, queue } = mirror.state;
    const track = playback?.track;
    const status = deckStatus(mirror);
    const over = Boolean(playback?.on_top.length);
    const failed = playback?.error && status !== "playing";
    const named = track ? splitTrack(track, library) : null;
    title.textContent = named?.song ?? t("mini_header.empty");
    by.textContent = failed ? t("mini_header.failed")
      : !named ? t(library?.shelf.length ? "mini_header.hint" : "mini_header.hint_empty")
      : named.artist || t("mini_header.no_channel");
    tempo.textContent = failed ? "" : tempoText(track, t);
    const spoken = [title, by, tempo].map((part) => part.textContent).filter(Boolean).join(", ");
    open.setAttribute("aria-label", `${t("mini_header.open")}: ${spoken}`);
    const shown = JSON.stringify([track?.ref, track?.title, track?.thumb]);
    if (shown !== covered) {
      covered = shown;
      art.replaceChildren(...(track ? [cover(track, true)] : []));
    }
    const word = busy(playback) || over ? "mini_header.pause"
      : status === "paused" ? "mini_header.resume" : status === "ended" ? "mini_header.again" : "mini_header.play";
    play.disabled = !track && !over && !queue?.history.length;
    play.title = t(word);
    root.toggleAttribute("data-pausing", word === "mini_header.pause");
    const anchored = `${status} ${playback?.anchor?.frame} ${playback?.anchor?.seconds}`;
    if (anchored !== mark) {
      mark = anchored;
      since = performance.now();
    }
    time();
  }

  play.addEventListener("click", () => told(send(playKey(mirror.state.playback), {})));
  pressUnderFinger(root, "button");
  document.addEventListener("visibilitychange", time);
  new ResizeObserver(time).observe(root);
  mirror.subscribe(draw);
  draw();
}
