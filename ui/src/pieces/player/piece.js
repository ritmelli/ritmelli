import { cover, whole } from "../cover.js";
import { clock } from "../deck/air.js";
import { pageKeys } from "../deck/keys.js";
import { seekBar } from "../deck/seek.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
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
 * shows, which a drag moves before the deck does. The bar that turns off under the focus, as when Esc stops the track,
 * passes the focus to play or pause, or, when that is off too, as after the stop of a record deleted from the shelf
 * with nothing in the history, to the first control of the page that shows and is on. On the phone that is the first
 * one after the bar, such as next, since the header above the player hides while the player shows. Space and Esc of
 * the page play, pause and stop the track, as on the deck.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { mirror, t } = tools;
  root.innerHTML = `<div class="art"></div><h2 class="title"></h2>
<p class="sub"><span></span><span class="bpm"></span></p>
<div class="time"><input class="bar" type="range" min="0" max="0" step="any" value="0">
<span class="elapsed"></span><span class="left"></span></div>
<div class="buttons"><button class="previous" type="button">${icon("previous")}</button>
<button class="toggle" type="button">${icon("play")}${icon("pause")}</button>
<button class="next" type="button">${icon("next")}</button></div>`;
  /** @param {string} selector */
  const part = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [art, title, artist, tempo, elapsed, left, toggler] =
    [".art", ".title", ".sub > span", ".bpm", ".elapsed", ".left", ".toggle"].map(part);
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
    title.textContent = named?.song ?? "";
    artist.textContent = named?.artist ?? "";
    tempo.textContent = bpm ? t("player.bpm", { bpm: bpmText(bpm) }) : "";
    const pictured = JSON.stringify([track?.ref, track?.thumb, track?.title]);
    if (pictured !== drawn) {
      drawn = pictured;
      art.replaceChildren(...(track ? [cover(track, false)] : []));
      const img = art.querySelector("img");
      if (img) whole(img);
    }
    const length = track?.duration ?? 0;
    const focused = document.activeElement === bar;
    bar.max = String(length);
    bar.disabled = !length;
    buttons.draw();
    if (focused && bar.disabled) {
      const controls = /** @type {HTMLElement[]} */ ([...document.querySelectorAll("button, input")]);
      [toggler, ...controls].find((each) => each.checkVisibility() && !each.matches(":disabled"))?.focus();
    }
    tick();
  }

  bar.setAttribute("aria-label", t("deck.position"));
  bar.addEventListener("input", showLeft);
  pageKeys(tools, buttons.toggle);
  mirror.subscribe(draw);
  mirror.hear(tick);
  draw();
}
