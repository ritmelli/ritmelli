import { told } from "../../notice.js";
import { said } from "../../texts.js";
import { bolded } from "../bold.js";
import { cover, whole } from "../cover.js";
import { clock, crossedNow, outgoingTrack } from "../deck/air.js";
import { pageKeys } from "../deck/keys.js";
import { seekBar } from "../deck/seek.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { resumable } from "../shelf/resume.js";
import { bpmText, speedText, tempoText } from "../tempo.js";
import { splitTitle, splitTrack } from "../title.js";

/** @import { PlaybackTrack } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const NAMES = '<strong class="title"></strong><span class="artist"></span>';

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/**
 * The player of the phone, as the approved prototype draws it: the big square cover of the track on the deck with
 * nothing over it, its song, its artist and its tempo, its time with the bar that seeks it, and previous, play or pause
 * and next. The song and the artist are those of its record when the track is one of the shelf, which knows the title of
 * its album. The cover takes the biggest picture YouTube has, drawn again only when the track, its picture or its title
 * changed. The time played shows at the left under the bar and the time left at the right, both at the second the bar
 * shows, which a drag moves before the deck does. Space and Esc of the page play, pause and stop the track, as on the
 * deck. While the track loads, Loading shows where its artist shows, in the room the artist keeps, so nothing under it
 * moves when the load ends. With nothing on the deck: an empty cover, Nothing playing, a hint that sends to the Shelf
 * pane, which holds the search, and Continue on the record that the hero of the desk offers, which plays it from where
 * it was left. An error of the deck takes the place of the artist or of the hint, and of Loading, in the color of an
 * alert, so it never reads as the empty player. When the part with the focus leaves or turns off, as Continue after its
 * tap, the bar when Esc stops the track, or play or pause when that play fails with nothing in the history, the focus
 * goes to Continue when it shows, else to play or pause, else to next, else to the title of the player.
 * While two tracks cross, from the handover until the track going out falls silent, the player says SYNC or FADE,
 * Crossing now, and the tempo of the beat with the speed the track coming in starts at when the plan knows it. Over the
 * room of the cover, the song and the artist, which keep it unseen, it shows both covers side by side, the one going out
 * smaller and dimmed, each over its song cut before " (" and its artist, so the transport stays where it is when they
 * start and stop crossing. Only where that room is short, as on a phone turned sideways, names that need more lines
 * than it keeps grow it and move the transport down by what they lack. The one going out is the track that
 * `outgoingTrack` of deck/air.js follows, as on the ambient. While they cross, each meter asks whether they still do.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { send, mirror, t } = tools;
  root.innerHTML = `<div class="crossing"><p class="status"></p>
<div class="covers"><div class="a"></div><div class="b"></div></div>
<div class="names"><div class="a">${NAMES}</div><div class="b">${NAMES}</div></div></div>
<div class="art"></div><h2 class="title"></h2>
<p class="sub"><span></span><span class="error" role="alert" hidden></span><span class="loading" hidden></span><span class="bpm"></span></p>
<div class="time"><input class="bar" type="range" min="0" max="0" step="any" value="0">
<span class="elapsed"></span><span class="left"></span></div>
<button class="continue" type="button" hidden>${icon("play")}<span></span></button>
<div class="buttons"><button class="previous" type="button">${icon("previous")}</button>
<button class="toggle" type="button">${icon("play")}${icon("pause")}</button>
<button class="next" type="button">${icon("next")}</button></div>`;
  /** @param {string} selector */
  const part = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [art, title, artist, error, loading, tempo, elapsed, left, from, status] = [".art", ":scope > .title",
    ".sub > span", ".error", ".loading", ".bpm", ".elapsed", ".left", ".continue span", ".status"].map(part);
  const onward = /** @type {HTMLButtonElement} */ (part(".continue"));
  const bar = /** @type {HTMLInputElement} */ (part(".bar"));
  const seeking = seekBar(bar, elapsed, tools, () => 1);
  const [over, keys] = [".crossing", ".buttons"].map(part);
  const buttons = transport(root, tools);
  const going = outgoingTrack(mirror);
  /** @type {WeakMap<HTMLElement, string>} */
  const drawn = new WeakMap();
  let room = 0;

  /** @param {PlaybackTrack | null | undefined} track */
  const named = (track) => (track ? splitTrack(track, mirror.state.library) : null);

  /**
   * @param {HTMLElement} box
   * @param {PlaybackTrack | null | undefined} track
   */
  function picture(box, track) {
    const pictured = JSON.stringify([track?.ref, track?.thumb, track?.title]);
    if (drawn.get(box) === pictured) return;
    drawn.set(box, pictured);
    const empty = Object.assign(document.createElement("span"), { className: "cover" });
    box.replaceChildren(track ? cover(track, false) : empty);
    const img = box.querySelector("img");
    if (img) whole(img);
  }

  /**
   * @param {"a" | "b"} side
   * @param {PlaybackTrack | null | undefined} track
   */
  function show(side, track) {
    const name = named(track);
    picture(part(`.covers .${side}`), track);
    part(`.names .${side} .title`).textContent = name?.song.split(" (")[0] ?? "";
    part(`.names .${side} .artist`).textContent = name?.artist ?? "";
  }

  /**
   * Lays the crossing over the room the parts it hides keep, from its top to the transport: as tall as they are, or as
   * its own parts when they need more, and with no room of its own in the column. It first takes at least the height
   * of its own parts as that room, so it squeezes none of them while their room is measured. A pane that shows
   * measures it again before the frame lays it out, so the player that comes back during a crossing that started out
   * of sight lays it out with its room from its first frame.
   */
  function fit() {
    if (!root.hasAttribute("data-crossing")) return;
    room = Math.max(room, over.offsetHeight);
    over.style.setProperty("--room", `${room}px`);
    room += keys.offsetTop - over.offsetTop - over.offsetHeight;
    over.style.setProperty("--room", `${room}px`);
  }

  function showLeft() {
    const text = `-${clock(Number(bar.max) - bar.valueAsNumber)}`;
    if (left.textContent !== text) left.textContent = text;
  }

  function tick() {
    seeking.tick();
    showLeft();
  }

  function draw() {
    const { playback, library, transition } = mirror.state;
    const track = playback?.track;
    const out = going();
    const done = crossedNow(mirror) !== null ? transition?.done : null;
    root.toggleAttribute("data-crossing", Boolean(done));
    if (done) {
      const [matched, speed] = [done.grid_out?.bpm, speedText(done.speed - 1)];
      const pace = matched ? ` · ${t("player.bpm", { bpm: bpmText(matched) })}${speed && ` (${speed})`}` : "";
      status.replaceChildren(...bolded(t(done.beat ? "player.crossing_sync" : "player.crossing_fade")), pace);
      show("a", out);
      show("b", track);
    }
    const name = named(track);
    const problem = playback?.error ? said(playback.error) : "";
    const kept = track ? null : resumable(mirror.state);
    const held = document.activeElement;
    title.textContent = name?.song ?? t("player.idle");
    artist.textContent = name?.artist ?? t(library?.shelf.length ? "player.hint" : "player.hint_empty");
    artist.hidden = Boolean(problem);
    if (error.textContent !== problem) error.textContent = problem;
    error.hidden = !problem;
    loading.hidden = playback?.status !== "loading" || Boolean(problem);
    tempo.textContent = tempoText(track, t);
    onward.hidden = !kept;
    if (kept) {
      onward.value = kept.id;
      from.textContent = t("player.continue", { time: clock(kept.last_position), title: splitTitle(kept).song });
    }
    picture(art, track);
    const length = track?.duration ?? 0;
    bar.max = String(length);
    bar.disabled = !length;
    buttons.draw();
    if (held && root.contains(held) && (!held.getClientRects().length || held.matches(":disabled"))) {
      const near = [onward, part(".toggle"), part(".next"), title];
      near.find((each) => each.getClientRects().length && !each.matches(":disabled"))?.focus({ preventScroll: true });
    }
    tick();
    fit();
  }

  bar.setAttribute("aria-label", t("deck.position"));
  bar.addEventListener("input", showLeft);
  title.tabIndex = -1;
  loading.textContent = t("player.loading");
  onward.addEventListener("click", () => told(send("play", { id: onward.value, resume: true })));
  pageKeys(tools, buttons.toggle);
  mirror.subscribe(draw);
  mirror.hear(() => {
    if (root.hasAttribute("data-crossing") && crossedNow(mirror) === null) draw();
    else tick();
  });
  const watch = new ResizeObserver(fit);
  for (const each of root.children) if (each !== over) watch.observe(each);
  document.addEventListener("ritmelli:pane", fit);
  draw();
}
