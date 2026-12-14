import { notice } from "../../notice.js";
import { cover } from "../cover.js";
import { icon } from "../icons.js";
import { playKey } from "../play.js";
import { pressUnderFinger } from "../press.js";
import { bpmText, tempoOf } from "../tempo.js";
import { splitTitle } from "../title.js";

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
 * on the deck, its song over its artist and its tempo, play or pause, and a thin bar of how far it played. The song,
 * the artist and the tempo are those of the player, and a long artist gives up its end before the tempo does. A tap anywhere on it but on play or pause opens the player, which the layout
 * does on a click of its open button. The clock of the bar runs only while the track plays and the mini header shows
 * on a page in sight, and it starts again as the page or the mini header comes back into view.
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
    const ran = playback?.status === "playing" ? (performance.now() - since) / 1000 : 0;
    const at = (playback?.anchor?.seconds ?? 0) + ran;
    const shown = playback?.repeat ? at % duration : Math.min(at, duration);
    progress.style.setProperty("--played", duration ? String(shown / duration) : "0");
  }

  function time() {
    const playback = mirror.state.playback;
    const runs = playback?.status === "playing" && playback.track?.duration && !document.hidden && root.checkVisibility();
    clearInterval(ticking);
    ticking = runs ? setInterval(drawTime, TICK_MS) : 0;
    drawTime();
  }

  function draw() {
    const { playback, library, queue } = mirror.state;
    const track = playback?.track;
    const status = playback?.status;
    const over = Boolean(playback?.on_top.length);
    const failed = playback?.error && status !== "playing";
    const record = track && library?.shelf.find((each) => `shelf:${each.id}` === track.ref);
    const named = track ? splitTitle(record ?? { ...track, album_title: null, album_artist: null }) : null;
    const bpm = named && !failed ? tempoOf(track) : null;
    title.textContent = named?.song ?? t("mini_header.empty");
    by.textContent = failed ? t("mini_header.failed")
      : !named ? t(library?.shelf.length ? "mini_header.hint" : "mini_header.hint_empty")
      : named.artist || t("mini_header.no_channel");
    tempo.textContent = bpm ? t("player.bpm", { bpm: bpmText(bpm) }) : "";
    const told = [title, by, tempo].map((part) => part.textContent).filter(Boolean).join(", ");
    open.setAttribute("aria-label", `${t("mini_header.open")}: ${told}`);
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

  play.addEventListener("click", async () => {
    const reply = await send(playKey(mirror.state.playback), {});
    if (!reply.ok) notice(reply.error);
  });
  pressUnderFinger(root, "button");
  document.addEventListener("visibilitychange", time);
  new ResizeObserver(time).observe(root);
  mirror.subscribe(draw);
  draw();
}
