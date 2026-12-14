import { notice } from "../../notice.js";
import { said } from "../../texts.js";
import { cover, whole } from "../cover.js";
import { clock, crossedNow, outgoingTrack, paceOf } from "../deck/air.js";
import { marquee } from "../deck/marquee.js";
import { seekBar } from "../deck/seek.js";
import { icon } from "../icons.js";
import { paintTrackSave, pressSave, saveButton } from "../save/button.js";
import { resumable } from "../shelf/resume.js";
import { bpmText, speedText } from "../tempo.js";
import { splitTitle } from "../title.js";
import { mount as visor } from "../visor/piece.js";

/** @import { LibraryRecord, PlaybackTrack } from "../../contract.js" */
/** @import { Covered } from "../cover.js" */
/** @import { Tools } from "../../main.js" */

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
 * The song and the artist of a track, from its record when the shelf holds it.
 * @param {PlaybackTrack} track
 * @param {readonly LibraryRecord[] | undefined} shelf
 */
function named(track, shelf) {
  const record = shelf?.find((each) => `shelf:${each.id}` === track.ref);
  return splitTitle(record ?? { ...track, album_title: null, album_artist: null });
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
 * when it does not fit, its artist, its tempo, its time with the bar that seeks it, and its save; with no track, Nothing
 * playing and the record to continue. While the tracks cross, in the overlap of a transition until the track going out
 * is silent, the live transition takes its place, with data-live on the hero: the cover going out, dimmer as the
 * crossfader moves on, the cover coming in, growing, the badge of the transition with its tempo, and the visor, which
 * the hero mounts. The error of the deck shows under the title of the track, under the heading of the live transition
 * while the tracks cross, or under Nothing playing. Hidden while the shelf is empty and the deck has neither a track
 * nor an error, as on the first open, when the focus it held goes to the pill of the search, which it does not open.
 * It listens to no key.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { send, mirror, t } = tools;
  root.innerHTML = `<div class="hero-normal"><span class="hero-cover"></span><div class="hero-info">
<div class="hero-heading"><h2 class="hero-title"><span class="marquee"></span></h2><p class="hero-subtitle"></p></div>
<div class="hero-artist-row"><span class="hero-artist"></span><span class="hero-tags"><span class="bpm-chip"></span></span></div>
<div class="progress-row"><span class="elapsed">0:00</span>
<span class="progress-track"><input class="bar" type="range" min="0" max="0" step="any" value="0"></span>
<span class="length">0:00</span></div></div></div>
<div class="hero-live"><div class="live-covers">
<div class="outgoing"><span class="live-cover"></span><strong></strong><span class="live-artist"></span></div>
<div class="incoming"><span class="live-cover"></span><strong></strong><span class="live-artist"></span></div></div>
<div class="live-heading"><h2>${t("hero.live")}</h2><span class="live-badge"><span class="kind"></span><span class="now"> · ${t("hero.crossing_now")}</span><span class="pace"></span></span></div>
<div class="live-visor"><section id="visor"></section></div></div>
<div class="hero-idle"><div class="idle-text"><h2 class="idle-title">${t("hero.nothing_playing")}</h2>
<p class="idle-sub">${t("hero.choose")}</p></div>
<button class="continue" type="button"><span class="pic"></span><span><small></small><strong></strong></span>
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
  const seeking = seekBar(bar, elapsed, { send, mirror, t }, () => 1);
  const write = marquee(heading, line);
  const save = saveButton("", "");
  const leaving = outgoingTrack(mirror);
  part("hero-tags").append(save);
  let written = "";

  /**
   * @param {HTMLElement} side
   * @param {PlaybackTrack | null} track
   */
  function face(side, track) {
    side.hidden = !track;
    if (!track) return;
    const [place, song, by] = /** @type {HTMLElement[]} */ ([...side.children]);
    const name = named(track, mirror.state.library?.shelf);
    picture(place, track, false);
    if (song.textContent !== name.song) Object.assign(song, { textContent: name.song, title: name.song });
    if (by.textContent !== name.artist) Object.assign(by, { textContent: name.artist, title: name.artist });
  }

  /**
   * The live transition while the tracks cross, with the error of the deck under its heading, else under the title, and
   * the time and the tempo of the track; the focus that leaves with a part goes to the bar, to Continue, to the hero,
   * or to the pill of the search.
   * @param {Element | null} held
   */
  function tick(held = document.activeElement) {
    const track = mirror.state.playback?.track;
    const crossing = track ? crossedNow(mirror) : null;
    live.hidden = crossing === null;
    playing.hidden = !track || crossing !== null;
    root.toggleAttribute("data-live", crossing !== null);
    if (crossing !== null) live.style.setProperty("--crossed", String(crossing));
    const after = track ? (crossing === null ? words : top) : null;
    if (after && error.previousElementSibling !== after) after.after(error);
    else if (!after && error.parentElement !== idleText) idleText.append(error);
    const { bpm, speed } = paceOf(mirror);
    const text = bpm ? `${t("hero.bpm", { bpm: bpmText(bpm) })} ${speed}`.trim() : "";
    if (chip.textContent !== text) chip.textContent = text;
    chip.hidden = !text;
    seeking.tick();
    if (held instanceof HTMLElement && root.contains(held) && !held.checkVisibility()) {
      const search = /** @type {HTMLElement | null} */ (document.querySelector("#search .pill"));
      const near = [track ? bar : onward, root, search].find((each) => each?.checkVisibility() && !each.matches(":disabled"));
      near?.focus({ preventScroll: true });
    }
  }

  function draw() {
    const { playback, library, transition } = mirror.state;
    const track = playback?.track;
    const problem = playback?.error ? said(playback.error) : "";
    const held = document.activeElement;
    const out = leaving();
    root.hidden = !track && !problem && !library?.shelf.length;
    idle.hidden = Boolean(track);
    if (track) {
      const { song, artist: by } = named(track, library?.shelf);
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
      face(outgoing, out);
      face(incoming, track);
    }
    const plan = transition?.done;
    const shift = plan?.beat ? speedText(plan.speed - 1) : "";
    const tempo = plan?.beat && plan.grid_out ? ` · ${t("hero.bpm", { bpm: bpmText(plan.grid_out.bpm) })}` : "";
    const how = t(plan?.beat ? "hero.sync" : "hero.fade");
    const paced = tempo && shift ? `${tempo} (${shift})` : tempo;
    if (kind.textContent !== how) kind.textContent = how;
    if (pace.textContent !== paced) pace.textContent = paced;
    paintTrackSave(save, mirror.state, t);
    const kept = resumable(mirror.state);
    onward.hidden = !kept;
    if (kept) {
      onward.value = kept.id;
      fromText.textContent = t("hero.continue_from", { time: clock(kept.last_position) });
      titleText.textContent = lines(splitTitle(kept).song)[0];
      picture(pic, { ...kept, ref: `shelf:${kept.id}` }, true);
    }
    if (error.textContent !== problem) Object.assign(error, { textContent: problem, title: problem });
    error.hidden = !problem;
    tick(held);
  }

  root.tabIndex = -1;
  bar.setAttribute("aria-label", t("deck.position"));
  save.addEventListener("click", () => pressSave(save, { send, mirror, t }));
  onward.addEventListener("click", () =>
    send("play", { id: onward.value, resume: true }).then((reply) => {
      if (!reply.ok) notice(reply.error);
    }),
  );
  visor(/** @type {HTMLElement} */ (root.querySelector("#visor")), tools);
  mirror.subscribe(draw);
  mirror.hear(() => tick());
  draw();
}
