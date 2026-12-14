import { cover, whole } from "../cover.js";
import { pageKeys } from "../deck/keys.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { tempoText } from "../tempo.js";
import { splitTrack } from "../title.js";

/** @import { Tools } from "../../main.js" */

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/**
 * The player of the phone, as the approved prototype draws it: the big square cover of the track on the deck with
 * nothing over it, its song, its artist and its tempo, and previous, play or pause and next. The song and the artist
 * are those of its record when the track is one of the shelf, which knows the title of its album. The cover takes the
 * biggest picture YouTube has, drawn again only when the track, its picture or its title changed. Space and Esc of the
 * page play, pause and stop the track, as on the deck.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { mirror, t } = tools;
  root.innerHTML = `<div class="art"></div><h2 class="title"></h2>
<p class="sub"><span></span><span class="bpm"></span></p>
<div class="buttons"><button class="previous" type="button">${icon("previous")}</button>
<button class="toggle" type="button">${icon("play")}${icon("pause")}</button>
<button class="next" type="button">${icon("next")}</button></div>`;
  /** @param {string} selector */
  const part = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [art, title, artist, tempo] = [".art", ".title", ".sub > span", ".bpm"].map(part);
  const buttons = transport(root, tools);
  let drawn = "";

  function draw() {
    const { playback, library } = mirror.state;
    const track = playback?.track;
    const named = track ? splitTrack(track, library) : null;
    title.textContent = named?.song ?? "";
    artist.textContent = named?.artist ?? "";
    tempo.textContent = tempoText(track, t);
    const pictured = JSON.stringify([track?.ref, track?.thumb, track?.title]);
    if (pictured !== drawn) {
      drawn = pictured;
      art.replaceChildren(...(track ? [cover(track, false)] : []));
      const img = art.querySelector("img");
      if (img) whole(img);
    }
    buttons.draw();
  }

  pageKeys(tools, buttons.toggle);
  mirror.subscribe(draw);
  draw();
}
