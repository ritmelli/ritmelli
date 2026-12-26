import { told } from "../../notice.js";
import { said } from "../../texts.js";
import { bolded } from "../bold.js";
import { picture } from "../cover.js";
import { clock, deckStatus, liveTransition, paceText, pairOf, transitionText } from "../deck/air.js";
import { carousel } from "../deck/carousel.js";
import { pageKeys } from "../deck/keys.js";
import { seekBar } from "../deck/seek.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { seen } from "../seen.js";
import { resumable } from "../shelf/resume.js";
import { tempoText } from "../tempo.js";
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
 * shows, which a drag moves before the deck does. Space and Esc play, pause and stop the track, by `pageKeys`. While the
 * track loads, Loading shows where its artist shows, in the room the artist keeps, so nothing under it
 * moves when the load ends. With nothing on the deck: an empty cover, Nothing playing, a hint that sends to the
 * magnifier at the top of the player, or to the Shelf pane or the magnifier once the shelf holds a record, and Continue
 * on the record that the hero of the desk offers, which plays it from where it was left. An error of the deck takes the
 * place of the artist or of the hint, and of Loading, in the color of an alert, so it never reads as the empty player.
 * When the part with the focus leaves or turns off, as Continue after its tap, the bar when Esc stops the track, or
 * play or pause when that play fails with nothing in the history, the focus goes to Continue when it shows, else to
 * play or pause, else to next, else to the title of the player.
 * Around the handover the player says SYNC or FADE, the phase of the transition and the tempo of the beat
 * with the speed the track coming in starts at when the plan knows it. Over the
 * room of the cover, the song and the artist, which keep it unseen, it shows both covers side by side, the one going out
 * smaller and dimmed, each over its song cut before " (" and its artist, so the transport stays where it is when they
 * start and stop crossing. Only where that room is short, as on a phone turned sideways, names that need more lines
 * than it keeps grow it and move the transport down by what they lack. The one going out is the track that
 * `liveTransition` of deck/air.js follows, as on the ambient.
 * For a role that may not send seek, the bar only shows the time. For one that may not send toggle, `pageKeys`
 * plays, pauses and stops nothing, the hint says to ask for a song, and the time hides, in the room it keeps, while the
 * track plays with no meter: the anchor alone would show a time that stands still.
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
  const seeking = seekBar(bar, elapsed, tools);
  const [over, keys] = [".crossing", ".buttons"].map(part);
  const buttons = transport(root, tools);
  const liveNow = liveTransition(mirror);
  const slide = carousel(root, over,
    [".art .cover", ":scope > .title", ".sub > span"],
    [".covers .a .cover", ".names .a .title", ".names .a .artist"],
    [".covers .b .cover", ".names .b .title", ".names .b .artist"]);
  let label = "";

  /** @param {PlaybackTrack | null | undefined} track */
  const named = (track) => (track ? splitTrack(track, mirror.state.library) : null);

  /**
   * Draws the cover of track in box, or an empty one with no track.
   * @param {HTMLElement} box
   * @param {PlaybackTrack | null | undefined} track
   */
  function coverIn(box, track) {
    if (track) picture(box, track, false);
    else if (box.dataset.drawn !== "") {
      box.dataset.drawn = "";
      box.replaceChildren(Object.assign(document.createElement("span"), { className: "cover" }));
    }
  }

  /**
   * @param {"a" | "b"} side
   * @param {PlaybackTrack | null | undefined} track
   */
  function show(side, track) {
    const name = named(track);
    coverIn(part(`.covers .${side}`), track);
    part(`.names .${side} .title`).textContent = name?.song.split(" (")[0] ?? "";
    part(`.names .${side} .artist`).textContent = name?.artist ?? "";
  }

  /**
   * Lays the crossing over the room the parts it hides keep, from its top to the transport: as tall as they are, or as
   * its own parts when they need more, and with no room of its own in the column. It first takes its own height as
   * that room, so it squeezes none of them while their room is measured. A pane that shows measures it again before
   * the frame lays it out, so the player that comes back during a crossing that started out of sight lays it out with
   * its room from its first frame.
   */
  function fit() {
    if (!root.hasAttribute("data-crossing")) return;
    let room = over.offsetHeight;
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
    const still = deckStatus(mirror) === "playing" && !mirror.meter;
    root.toggleAttribute("data-untimed", still && !mirror.caps.includes("toggle"));
  }

  function draw() {
    const { playback, library } = mirror.state;
    const track = playback?.track;
    const view = pairOf(liveNow());
    const move = slide(track?.ref ?? "", view?.out?.ref ?? "", view?.into.ref ?? "");
    root.toggleAttribute("data-crossing", Boolean(view));
    label = view ? transitionText(view.phase, t) : "";
    if (view) {
      const pace = paceText(view.plan, t, "player.bpm");
      const kind = view.plan.beat ? "player.crossing_sync" : "player.crossing_fade";
      status.replaceChildren(...bolded(t(kind, { phase: label })), pace && ` · ${pace}`);
      show("a", view.out);
      show("b", view.into);
    }
    const name = named(track);
    const problem = playback?.error ? said(playback.error) : "";
    const kept = track ? null : resumable(mirror.state);
    const held = document.activeElement;
    title.textContent = name?.song ?? t("player.idle");
    const hint = !mirror.caps.includes("toggle") ? "player.hint_remote"
      : library?.shelf.length ? "player.hint" : "player.hint_empty";
    artist.textContent = name?.artist ?? t(hint);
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
    coverIn(art, track);
    const length = track?.duration ?? 0;
    bar.max = String(length);
    const seeks = mirror.caps.includes("seek");
    bar.disabled = !length || !seeks;
    bar.toggleAttribute("data-read-only", !seeks);
    buttons.draw();
    if (held && root.contains(held) && (!seen(held) || held.matches(":disabled"))) {
      const near = [onward, part(".toggle"), part(".next"), title];
      near.find((each) => seen(each) && !each.matches(":disabled"))?.focus({ preventScroll: true });
    }
    tick();
    fit();
    move?.();
  }

  bar.setAttribute("aria-label", t("deck.position"));
  bar.addEventListener("input", showLeft);
  title.tabIndex = -1;
  loading.textContent = t("player.loading");
  onward.addEventListener("click", () => told(send("play", { id: onward.value, resume: true })));
  pageKeys(tools, buttons.toggle);
  mirror.subscribe(draw);
  mirror.hear(() => {
    const view = pairOf(liveNow());
    if ((view ? transitionText(view.phase, t) : "") !== label) draw();
    else tick();
  });
  const watch = new ResizeObserver(fit);
  watch.observe(/** @type {HTMLElement} */ (root.parentElement));
  for (const each of root.children) if (each !== over) watch.observe(each);
  document.addEventListener("ritmelli:pane", fit);
  draw();
  return { crossing: over };
}
