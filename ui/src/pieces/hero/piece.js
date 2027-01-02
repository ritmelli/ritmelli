import { notice } from "../../notice.js";
import { said } from "../../texts.js";
import { picture } from "../cover.js";
import { clock, paceOf, paceText, pairOf, transitionText } from "../deck/air.js";
import { carousel, settleWave } from "../deck/carousel.js";
import { marquee } from "../deck/marquee.js";
import { seekBar } from "../deck/seek.js";
import { icon } from "../icons.js";
import { partOf } from "../part.js";
import { refract } from "../refraction.js";
import { paintTrackSave, pressSave, saveButton } from "../save/button.js";
import "../sheen.js";
import { resumable } from "../shelf/resume.js";
import { bpmText } from "../tempo.js";
import { splitTitle, splitTrack } from "../title.js";
import { playedAt } from "../visor/overview.js";
import { mount as visor } from "../visor/piece.js";
import { STEP_S, loudestOf, onWave, waveOf } from "../visor/waves.js";

/** @import { EffectsPlan, PlaybackTrack } from "../../contract.js" */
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
 * The hero of the desk: the track on the deck, with its cover, its song on two lines whose first one runs as a marquee
 * when it does not fit, its artist, its tempo, the bars of its waveform with the part played lit, its time with the bar
 * that seeks it, and its save; with no track, Nothing playing and the record to continue. Around the handover the live
 * transition takes its place, with data-live on the hero. The current cover moves left to reveal the next one,
 * the badge and the visor. Once the first track falls silent the next cover takes its place and the visor
 * finishes in the room of the bars. The error of the deck shows under the title of the
 * track, under the heading of the live transition while the tracks cross, or under Nothing playing. A new text of the
 * error takes off data-short, the mark the layout set for the text before, so the error takes its lines and the layout,
 * which watches the height of the hero and of its text, marks it again only where the hero still lacks the room. Hidden
 * while the shelf is empty and the deck has neither a track nor an error, as on the first open, when the focus it held
 * goes to the pill of the search, which it does not open. It listens to no key.
 * The waveform is the one the visor asks for, kept by visor/waves.js: the hero sends no request of its own. With none
 * kept yet, the hero shows the bar alone, under the empty room of the bars, and while the page is hidden it leaves the
 * bars as they are. It draws up to MOST_BARS bars, as many as fit in their row at their gap.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { send, mirror, t } = tools;
  root.innerHTML = `<div class="hero-normal"><span class="hero-cover"></span><div class="hero-info"><div class="hero-text">
<div class="hero-heading"><h2 class="hero-title"><span class="marquee"></span></h2><p class="hero-subtitle"></p></div>
<div class="hero-artist-row"><span class="hero-artist"></span><span class="hero-tags"><span class="bpm-chip"></span></span></div></div>
<div class="hero-wave"><div class="waves" aria-hidden="true">${"<span></span>".repeat(MOST_BARS)}</div></div>
<div class="progress-row"><span class="elapsed">0:00</span>
<span class="progress-track"><input class="bar" type="range" min="0" max="0" step="any" value="0"></span>
<span class="length">0:00</span></div></div></div>
<div class="hero-live"><div class="live-covers">
<div class="outgoing"><span class="live-cover"></span><strong></strong><span class="live-artist"></span></div>
<div class="incoming"><span class="live-cover"></span><strong></strong><span class="live-artist"></span></div></div>
<div class="live-heading"><h2>${t("hero.live")}</h2><span class="live-badge"><span class="kind"></span><span class="now"></span><span class="pace"></span></span></div>
<div class="live-visor"><section id="visor"></section></div></div>
<div class="hero-idle"><div class="idle-text"><h2 class="idle-title">${t("hero.nothing_playing")}</h2>
<p class="idle-sub">${t("hero.choose")}</p></div>
<button class="continue glass-anchored sheen" type="button"><span class="pic"></span>
<span class="continue-text"><small></small><strong></strong></span>
<span class="go">${icon("play")}</span></button></div>
<p class="error" role="alert" hidden></p>`;
  /** @param {string} name */
  const part = (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`));
  const [playing, idle, words, heading, line, subtitle, artist, chip] =
    ["hero-normal", "hero-idle", "hero-heading", "hero-title", "marquee", "hero-subtitle", "hero-artist", "bpm-chip"].map(part);
  const [big, elapsed, length, idleText, pic, fromText, titleText, error] =
    ["hero-cover", "elapsed", "length", "idle-text", "pic", "continue small", "continue strong", "error"].map(part);
  const [live, outgoing, incoming, top, kind, pace] =
    ["hero-live", "outgoing", "incoming", "live-heading", "live-badge .kind", "live-badge .pace"].map(part);
  const bar = /** @type {HTMLInputElement} */ (part("bar"));
  const onward = /** @type {HTMLButtonElement} */ (part("continue"));
  const waves = part("waves");
  const bars = /** @type {HTMLElement[]} */ ([...waves.children]);
  const seeking = seekBar(bar, elapsed, { send, mirror, t });
  const write = marquee(heading, line);
  const save = saveButton("", "");
  const stage = part("live-visor"), slot = part("hero-wave");
  const screen = /** @type {HTMLElement} */ (root.querySelector("#visor"));
  const summary = {
    hero: root, slot, screen, refresh: tick, span: 0, width: 0, tall: 0, thickness: 0, lit: "", dim: "",
    levels: /** @type {number[]} */ ([]),
  };
  const liveNow = visor(screen, tools, summary);
  const slide = carousel(root, live,
    [".hero-cover", ".hero-title", ".hero-artist"],
    [".outgoing .live-cover", ".outgoing strong", ".outgoing .live-artist"],
    [".incoming .live-cover", ".incoming strong", ".incoming .live-artist"]);
  const now = part("live-badge .now");
  /** @type {EffectsPlan | null} */
  let displayed = null;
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
      summary.span = span;
      summary.levels = levelsOf(wave, span, fit);
      summary.levels.forEach((level, at) => bars[at].style.setProperty("--level", level.toFixed(3)));
      bars.forEach((each, at) => {
        each.hidden = at >= fit;
      });
    }
    const played = playedAt(bar.valueAsNumber, span, fit);
    for (let at = Math.min(lit, played); at < Math.max(lit, played); at++) {
      bars[at].classList.toggle("played", at < played);
    }
    lit = played;
  }

  /**
   * @param {HTMLElement} side
   * @param {PlaybackTrack | null} track
   */
  function face(side, track) {
    side.hidden = !track;
    if (!track) return;
    const [place, song, by] = /** @type {HTMLElement[]} */ ([...side.children]);
    const name = splitTrack(track, mirror.state.library);
    picture(place, track, false);
    if (song.textContent !== name.song) Object.assign(song, { textContent: name.song, title: name.song });
    if (by.textContent !== name.artist) Object.assign(by, { textContent: name.artist, title: name.artist });
  }

  /**
   * The live transition around the handover, with the error of the deck under its heading, else under the title, and
   * the time and the tempo of the track; the focus that leaves with a part goes to the bar, to Continue, to the hero,
   * or to the pill of the search.
   * @param {Element | null} held
   */
  function tick(held = document.activeElement) {
    const track = mirror.state.playback?.track;
    const transition = liveNow();
    const tail = transition?.phase === "complete";
    const view = pairOf(transition);
    const move = slide(track?.ref ?? "", view?.out?.ref ?? "", view?.into.ref ?? "");
    if (view) {
      if (displayed !== view.plan) {
        face(outgoing, view.out);
        face(incoming, view.into);
        kind.textContent = t(view.plan.beat ? "hero.sync" : "hero.fade");
        const tempo = paceText(view.plan, t, "hero.bpm");
        pace.textContent = tempo && ` · ${tempo}`;
      }
      const label = ` · ${transitionText(view.phase, t)}`;
      if (now.textContent !== label) now.textContent = label;
      live.style.setProperty("--crossed", String(view.progress));
    }
    const surface = tail ? slot : live;
    const from = tail && stage.parentElement === live && !live.hidden ? screen.getBoundingClientRect() : null;
    const bottom = from ? root.getBoundingClientRect().bottom : 0;
    // The desk reclaims the space it took from the two covers as soon as the single cover returns.
    if (from && move) live.style.setProperty("--live-short", root.style.getPropertyValue("--live-short"));
    if (view && live.hidden) live.style.removeProperty("--live-short");
    live.hidden = !view;
    if (stage.parentElement !== surface) {
      slot.style.removeProperty("--overview");
      surface.append(stage);
      // A wave that is already on screen skips the entrance under the next pair of covers.
      for (const animation of stage.getAnimations()) animation.cancel();
    }
    displayed = view?.plan ?? null;
    playing.hidden = !track || Boolean(view);
    root.toggleAttribute("data-live", Boolean(view));
    const after = track ? (view ? top : words) : null;
    if (after && error.previousElementSibling !== after) after.after(error);
    else if (!after && error.parentElement !== idleText) idleText.append(error);
    const { bpm, speed } = paceOf(mirror);
    const text = bpm ? `${t("hero.bpm", { bpm: bpmText(bpm) })} ${speed}`.trim() : "";
    if (chip.textContent !== text) chip.textContent = text;
    chip.hidden = !text;
    seeking.tick();
    drawWaves();
    // The desk moves the YouTube notice when the covers change. Measure after its observer, before paint.
    if (move || from?.width) queueMicrotask(() => {
      if (displayed !== (view?.plan ?? null) || stage.parentElement !== surface) return;
      move?.();
      if (from?.width) settleWave(root, bottom, stage, from);
    });
    if (held instanceof HTMLElement && root.contains(held) && !held.checkVisibility()) {
      const search = /** @type {HTMLElement | null} */ (document.querySelector("#search .pill"));
      const near = [track ? bar : onward, root, search].find((each) => each?.checkVisibility() && !each.matches(":disabled"));
      near?.focus({ preventScroll: true });
    }
  }

  function draw() {
    const { playback, library } = mirror.state;
    const track = playback?.track;
    const problem = playback?.error ? said(playback.error) : "";
    const held = document.activeElement;
    root.hidden = !track && !problem && !library?.shelf.length;
    idle.hidden = Boolean(track);
    if (track) {
      const { song, artist: by } = splitTrack(track, library);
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
    if (error.textContent !== problem) {
      Object.assign(error, { textContent: problem, title: problem });
      root.removeAttribute("data-short");
    }
    error.hidden = !problem;
    tick(held);
  }

  root.tabIndex = -1;
  bar.setAttribute("aria-label", t("deck.position"));
  save.addEventListener("click", () => pressSave(save, { send, mirror, t }));
  refract(onward, "anchored");
  onward.addEventListener("click", () =>
    send("play", { id: onward.value, resume: true }).then((reply) => {
      if (!reply.ok) notice(reply.error);
    }),
  );
  bar.addEventListener("input", drawWaves);
  onWave(drawWaves);
  new ResizeObserver(([{ contentRect }]) => {
    summary.width = contentRect.width;
    const style = getComputedStyle(waves), stripe = getComputedStyle(bars[0]);
    summary.tall = contentRect.height - parseFloat(stripe.marginBottom);
    summary.thickness = parseFloat(stripe.flexBasis);
    summary.lit = style.getPropertyValue("--lit-bar");
    summary.dim = style.getPropertyValue("--dim-bar");
    const gap = parseFloat(style.columnGap);
    const room = summary.thickness + gap;
    fit = Math.min(MOST_BARS, Math.floor((contentRect.width + gap) / room));
    tick();
  }).observe(waves);
  mirror.subscribe(draw);
  mirror.hear(() => tick());
  draw();
  return { text: partOf(root, ".hero-info"), outgoingCover: partOf(root, ".outgoing .live-cover") };
}
