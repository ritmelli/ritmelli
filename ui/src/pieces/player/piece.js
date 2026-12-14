import { told } from "../../notice.js";
import { said } from "../../texts.js";
import { cover, whole } from "../cover.js";
import { clock } from "../deck/air.js";
import { pageKeys } from "../deck/keys.js";
import { seekBar } from "../deck/seek.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { resumable } from "../shelf/resume.js";
import { bpmText, tempoOf } from "../tempo.js";
import { splitTitle } from "../title.js";

/** @import { Tools } from "../../main.js" */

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
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { send, mirror, t } = tools;
  root.innerHTML = `<div class="art"></div><h2 class="title"></h2>
<p class="sub"><span></span><span class="error" role="alert" hidden></span><span class="loading" hidden></span><span class="bpm"></span></p>
<div class="time"><input class="bar" type="range" min="0" max="0" step="any" value="0">
<span class="elapsed"></span><span class="left"></span></div>
<button class="continue" type="button" hidden>${icon("play")}<span></span></button>
<div class="buttons"><button class="previous" type="button">${icon("previous")}</button>
<button class="toggle" type="button">${icon("play")}${icon("pause")}</button>
<button class="next" type="button">${icon("next")}</button></div>`;
  /** @param {string} selector */
  const part = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [art, title, artist, error, loading, tempo, elapsed, left, from] =
    [".art", ".title", ".sub > span", ".error", ".loading", ".bpm", ".elapsed", ".left", ".continue span"].map(part);
  const onward = /** @type {HTMLButtonElement} */ (part(".continue"));
  const bar = /** @type {HTMLInputElement} */ (part(".bar"));
  const seeking = seekBar(bar, elapsed, tools, () => 1);
  const buttons = transport(root, tools);
  let drawn = "";

  function showLeft() {
    const text = `-${clock(Number(bar.max) - bar.valueAsNumber)}`;
    if (left.textContent !== text) left.textContent = text;
  }

  function tick() {
    seeking.tick();
    showLeft();
  }

  function draw() {
    const { playback, library } = mirror.state;
    const track = playback?.track;
    const record = track && library?.shelf.find((each) => `shelf:${each.id}` === track.ref);
    const named = track ? splitTitle(record ?? { ...track, album_title: null, album_artist: null }) : null;
    const bpm = tempoOf(track);
    const problem = playback?.error ? said(playback.error) : "";
    const kept = track ? null : resumable(mirror.state);
    const held = document.activeElement;
    title.textContent = named?.song ?? t("player.idle");
    artist.textContent = named?.artist ?? t(library?.shelf.length ? "player.hint" : "player.hint_empty");
    artist.hidden = Boolean(problem);
    if (error.textContent !== problem) error.textContent = problem;
    error.hidden = !problem;
    loading.hidden = playback?.status !== "loading" || Boolean(problem);
    tempo.textContent = bpm ? t("player.bpm", { bpm: bpmText(bpm) }) : "";
    onward.hidden = !kept;
    if (kept) {
      onward.value = kept.id;
      from.textContent = t("player.continue", { time: clock(kept.last_position), title: splitTitle(kept).song });
    }
    const pictured = JSON.stringify([track?.ref, track?.thumb, track?.title]);
    if (pictured !== drawn) {
      drawn = pictured;
      const empty = Object.assign(document.createElement("span"), { className: "cover" });
      art.replaceChildren(track ? cover(track, false) : empty);
      const img = art.querySelector("img");
      if (img) whole(img);
    }
    const length = track?.duration ?? 0;
    const focused = document.activeElement === bar;
    bar.max = String(length);
    bar.disabled = !length;
    buttons.draw();
    if (held && root.contains(held) && (!held.checkVisibility() || held.matches(":disabled"))) {
      const near = [onward, part(".toggle"), part(".next"), title];
      near.find((each) => each.checkVisibility() && !each.matches(":disabled"))?.focus({ preventScroll: true });
    }
    tick();
  }

  bar.setAttribute("aria-label", t("deck.position"));
  bar.addEventListener("input", showLeft);
  title.tabIndex = -1;
  loading.textContent = t("player.loading");
  onward.addEventListener("click", () => told(send("play", { id: onward.value, resume: true })));
  pageKeys(tools, buttons.toggle);
  mirror.subscribe(draw);
  mirror.hear(tick);
  draw();
}
