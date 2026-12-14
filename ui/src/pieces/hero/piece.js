import { notice } from "../../notice.js";
import { said } from "../../texts.js";
import { cover, whole } from "../cover.js";
import { clock, paceOf } from "../deck/air.js";
import { marquee } from "../deck/marquee.js";
import { seekBar } from "../deck/seek.js";
import { icon } from "../icons.js";
import { paintTrackSave, pressSave, saveButton } from "../save/button.js";
import { resumable } from "../shelf/resume.js";
import { bpmText } from "../tempo.js";
import { splitTitle } from "../title.js";
import { STEP_S, loudestOf, onWave, waveOf } from "../visor/waves.js";

/** @import { Covered } from "../cover.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Wave } from "../visor/waves.js" */

const MOST_BARS = 84;
const LOWEST = 0.08;

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/**
 * A song on the two lines of the hero, as the approved prototype of the glass desk writes it: up to its first " (", and
 * from there on, such as "The Days" and "(NOTION Remix)".
 * @param {string} song
 */
function lines(song) {
  const cut = song.indexOf(" (");
  return cut > 0 ? [song.slice(0, cut), song.slice(cut + 1)] : [song, ""];
}

/**
 * The height of each of count bars over span seconds of the track, as a share of the tallest one and never under
 * LOWEST: the mean level of the columns of the waveform in its part of the track, each column as tall as its loudest
 * band, as the visor draws it. A part the waveform does not reach yet, as of a stream the deck still reads, has no bar,
 * and nor does any part with no waveform yet.
 * @param {Wave | null} wave
 * @param {number} span
 * @param {number} count
 */
function levelsOf(wave, span, count) {
  if (!wave?.count) return Array.from({ length: count }, () => 0);
  const per = span / STEP_S / count;
  const means = Array.from({ length: count }, (_, at) => {
    const from = Math.floor(at * per);
    const to = Math.min(Math.max(Math.floor((at + 1) * per), from + 1), wave.count);
    let sum = 0;
    for (let i = from; i < to; i++) sum += wave.height[loudestOf(wave.bytes, i)];
    return to > from ? sum / (to - from) : -1;
  });
  const top = Math.max(...means) || 1;
  return means.map((mean) => (mean < 0 ? 0 : Math.max(LOWEST, mean / top)));
}

/**
 * Draws the cover of a track in `place`, again only when the track, its picture or its title changed. A big one takes
 * the biggest picture YouTube has.
 * @param {HTMLElement} place
 * @param {Covered} track
 * @param {boolean} small
 */
function picture(place, track, small) {
  const drawn = JSON.stringify([track.ref, track.thumb, track.title]);
  if (place.dataset.drawn === drawn) return;
  place.dataset.drawn = drawn;
  place.replaceChildren(cover(track, small));
  const img = place.querySelector("img");
  if (img && !small) whole(img);
}

/**
 * The hero of the desk: the track on the deck, with its cover, its song on two lines whose first one runs as a marquee
 * when it does not fit, its artist, its tempo, the bars of its waveform with the part played lit, its time with the bar
 * that seeks it, and its save; with no track, Nothing playing and the record to continue. The error of the deck shows
 * under the title in both. Hidden while the shelf is empty and the deck has neither a track nor an error, as on the
 * first open, when the focus it held goes to the pill of the search, which it does not open. It listens to no key.
 * The waveform is the one the visor asks for, kept by visor/waves.js: the hero sends no request of its own. With none
 * kept yet, the hero shows the bar alone, under the empty room of the bars, and while the page is hidden it leaves the
 * bars as they are. It draws up to MOST_BARS bars, as many as fit in their row at their gap.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.innerHTML = `<div class="hero-normal"><span class="hero-cover"></span><div class="hero-info"><div class="hero-text">
<div class="hero-heading"><h2 class="hero-title"><span class="marquee"></span></h2><p class="hero-subtitle"></p></div>
<div class="hero-artist-row"><span class="hero-artist"></span><span class="hero-tags"><span class="bpm-chip"></span></span></div></div>
<div class="waves" aria-hidden="true">${"<span></span>".repeat(MOST_BARS)}</div>
<div class="progress-row"><span class="elapsed">0:00</span>
<span class="progress-track"><input class="bar" type="range" min="0" max="0" step="any" value="0"></span>
<span class="length">0:00</span></div></div></div>
<div class="hero-idle"><div class="idle-text"><h2 class="idle-title">${t("hero.nothing_playing")}</h2>
<p class="idle-sub">${t("hero.choose")}</p></div>
<button class="continue" type="button"><span class="pic"></span><span><small></small><strong></strong></span>
<span class="go">${icon("play")}</span></button></div>
<p class="error" role="alert" hidden></p>`;
  /** @param {string} name */
  const part = (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`));
  const [playing, idle, details, words, heading, line, subtitle, artist, chip] =
    ["hero-normal", "hero-idle", "hero-text", "hero-heading", "hero-title", "marquee", "hero-subtitle", "hero-artist", "bpm-chip"].map(part);
  const [big, elapsed, length, idleText, pic, fromText, titleText, error] =
    ["hero-cover", "elapsed", "length", "idle-text", "pic", "continue small", "continue strong", "error"].map(part);
  const bar = /** @type {HTMLInputElement} */ (part("bar"));
  const onward = /** @type {HTMLButtonElement} */ (part("continue"));
  const waves = part("waves");
  const bars = /** @type {HTMLElement[]} */ ([...waves.children]);
  const seeking = seekBar(bar, elapsed, { send, mirror, t }, () => 1);
  const write = marquee(heading, line);
  const save = saveButton("", "");
  part("hero-tags").append(save);
  let written = "";
  /** @type {Wave | null} */
  let measured = null;
  let measuredFor = "";
  let lit = 0;
  let fit = 0;

  /**
   * The bars of the waveform of the track on deck that fit, over the longer of the track and its waveform, lit up to
   * the time of the bar; nothing while the page is hidden.
   */
  function drawWaves() {
    if (document.hidden) return;
    const wave = waveOf(mirror.state.playback?.track?.ref ?? "");
    const span = Math.max(Number(bar.max), (wave?.count ?? 0) * STEP_S);
    if (wave !== measured || `${span} ${fit}` !== measuredFor) {
      [measured, measuredFor] = [wave, `${span} ${fit}`];
      levelsOf(wave, span, fit).forEach((level, at) => bars[at].style.setProperty("--level", level.toFixed(3)));
      bars.forEach((each, at) => {
        each.hidden = at >= fit;
      });
    }
    const played = span && Math.ceil((bar.valueAsNumber / span) * fit);
    for (let at = Math.min(lit, played); at < Math.max(lit, played); at++) {
      bars[at].classList.toggle("played", at < played);
    }
    lit = played;
  }

  function tick() {
    const { bpm, speed } = paceOf(mirror);
    const text = bpm ? `${t("hero.bpm", { bpm: bpmText(bpm) })} ${speed}`.trim() : "";
    if (chip.textContent !== text) chip.textContent = text;
    chip.hidden = !text;
    seeking.tick();
    drawWaves();
  }

  function draw() {
    const { playback, library } = mirror.state;
    const track = playback?.track;
    const problem = playback?.error ? said(playback.error) : "";
    const held = document.activeElement;
    root.hidden = !track && !problem && !library?.shelf.length;
    playing.hidden = !track;
    idle.hidden = Boolean(track);
    if (track) {
      const record = library?.shelf.find((each) => `shelf:${each.id}` === track.ref);
      const { song, artist: by } = splitTitle(record ?? { ...track, album_title: null, album_artist: null });
      const [first, second] = lines(song);
      if (song !== written) {
        written = song;
        heading.title = song;
        write(first);
      }
      if (subtitle.textContent !== second) subtitle.textContent = second;
      if (artist.textContent !== by) artist.textContent = by;
      picture(big, track, false);
      const seconds = track.duration ?? 0;
      bar.max = String(seconds);
      bar.disabled = !seconds;
      length.textContent = clock(seconds);
    }
    paintTrackSave(save, mirror.state, t);
    const kept = resumable(mirror.state);
    onward.hidden = !kept;
    if (kept) {
      onward.value = kept.id;
      fromText.textContent = t("hero.continue_from", { time: clock(kept.last_position) });
      titleText.textContent = lines(splitTitle(kept).song)[0];
      picture(pic, { ...kept, ref: `shelf:${kept.id}` }, true);
    }
    if (track && error.parentElement !== details) words.after(error);
    else if (!track && error.parentElement !== idleText) idleText.append(error);
    if (error.textContent !== problem) Object.assign(error, { textContent: problem, title: problem });
    error.hidden = !problem;
    if (held instanceof HTMLElement && root.contains(held) && !held.checkVisibility()) {
      const search = /** @type {HTMLElement | null} */ (document.querySelector("#search .pill"));
      const near = [track ? bar : onward, root, search].find((each) => each?.checkVisibility() && !each.matches(":disabled"));
      near?.focus({ preventScroll: true });
    }
    tick();
  }

  root.tabIndex = -1;
  bar.setAttribute("aria-label", t("deck.position"));
  save.addEventListener("click", () => pressSave(save, { send, mirror, t }));
  onward.addEventListener("click", () =>
    send("play", { id: onward.value, resume: true }).then((reply) => {
      if (!reply.ok) notice(reply.error);
    }),
  );
  bar.addEventListener("input", drawWaves);
  onWave(drawWaves);
  new ResizeObserver(([{ contentRect }]) => {
    const gap = parseFloat(getComputedStyle(waves).columnGap);
    const room = parseFloat(getComputedStyle(bars[0]).flexBasis) + gap;
    fit = Math.min(MOST_BARS, Math.floor((contentRect.width + gap) / room));
    drawWaves();
  }).observe(waves);
  mirror.subscribe(draw);
  mirror.hear(tick);
  draw();
}
