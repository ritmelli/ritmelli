import { bolded } from "../bold.js";
import { cover, whole } from "../cover.js";
import { crossed, position, since } from "../deck/air.js";
import { pageKeys } from "../deck/keys.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { bpmText, speedText, tempoOf } from "../tempo.js";
import { splitTitle } from "../title.js";

/** @import { PlaybackTrack } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const SIDE = '<div></div><strong class="title"></strong><span class="artist"></span>';

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/**
 * The player of the phone, as the approved prototype draws it: the big square cover of the track on the deck with
 * nothing over it, its song, its artist and its tempo, and previous, play or pause and next. The song and the artist
 * are those of its record when the track is one of the shelf, which knows the title of its album. A cover takes the
 * biggest picture YouTube has, drawn again only when its track, its picture or its title changed. Space and Esc of the
 * page play, pause and stop the track, as on the deck.
 * While two tracks cross, from the handover until the track going out falls silent, the player says SYNC or FADE,
 * Crossing now, and the tempo of the beat with the speed the track coming in starts at when the plan knows it. In place
 * of the cover, the song and the artist, it shows both covers side by side, the one going out smaller and dimmed, each
 * with its song cut before " (" and its artist, over the transport. The one going out is the track the player showed
 * in the last state before a new plan of the transition; with none seen, as when the page opens during the overlap, it
 * is the last track of the history. While they cross, each meter asks whether they still do.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { mirror, t } = tools;
  root.innerHTML = `<div class="art"></div><h2 class="title"></h2>
<p class="sub"><span></span><span class="bpm"></span></p>
<div class="crossing"><p class="status"></p>
<div class="pair"><div class="a">${SIDE}</div><div class="b">${SIDE}</div></div></div>
<div class="buttons"><button class="previous" type="button">${icon("previous")}</button>
<button class="toggle" type="button">${icon("play")}${icon("pause")}</button>
<button class="next" type="button">${icon("next")}</button></div>`;
  /** @param {string} selector */
  const part = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const parts = [".art", ":scope > .title", ".sub > span", ".bpm", ".status", ".a", ".b"];
  const [art, title, artist, tempo, status, a, b] = parts.map(part);
  const buttons = transport(root, tools);
  /** @type {WeakMap<HTMLElement, string>} */
  const drawn = new WeakMap();
  let plan = "null";
  /** @type {PlaybackTrack | null} */
  let seen = null;
  /** @type {PlaybackTrack | null} */
  let going = null;

  /** @param {PlaybackTrack | null | undefined} track */
  function named(track) {
    const record = track && mirror.state.library?.shelf.find((each) => `shelf:${each.id}` === track.ref);
    return track ? splitTitle(record ?? { ...track, album_title: null, album_artist: null }) : null;
  }

  /**
   * @param {HTMLElement} box
   * @param {PlaybackTrack | null | undefined} track
   */
  function picture(box, track) {
    const pictured = JSON.stringify([track?.ref, track?.thumb, track?.title]);
    if (drawn.get(box) === pictured) return;
    drawn.set(box, pictured);
    box.replaceChildren(...(track ? [cover(track, false)] : []));
    const img = box.querySelector("img");
    if (img) whole(img);
  }

  /**
   * @param {HTMLElement} side
   * @param {PlaybackTrack | null | undefined} track
   */
  function show(side, track) {
    const [box, song, by] = /** @type {HTMLElement[]} */ ([...side.children]);
    const name = named(track);
    picture(box, track);
    song.textContent = name?.song.split(" (")[0] ?? "";
    by.textContent = name?.artist ?? "";
  }

  /** The plan of the transition while its two tracks cross, else null. */
  function across() {
    const { transition } = mirror.state;
    const done = transition?.stage === "overlap" ? transition.done : null;
    return done && crossed(done, since(done, position(mirror))) !== null ? done : null;
  }

  function draw() {
    const { playback, queue, transition } = mirror.state;
    const track = playback?.track;
    const now = JSON.stringify(transition?.done ?? null);
    if (now !== plan) going = seen;
    [plan, seen] = [now, track ?? null];
    const done = across();
    root.toggleAttribute("data-crossing", Boolean(done));
    if (done) {
      const [matched, speed] = [done.grid_out?.bpm, speedText(done.speed - 1)];
      const pace = matched ? ` · ${t("player.bpm", { bpm: bpmText(matched) })}${speed && ` (${speed})`}` : "";
      status.replaceChildren(...bolded(t(done.beat ? "player.crossing_sync" : "player.crossing_fade")), pace);
      show(a, going ?? queue?.history.at(-1));
      show(b, track);
    }
    const name = named(track);
    const bpm = tempoOf(track);
    title.textContent = name?.song ?? "";
    artist.textContent = name?.artist ?? "";
    tempo.textContent = bpm ? t("player.bpm", { bpm: bpmText(bpm) }) : "";
    picture(art, track);
    buttons.draw();
  }

  pageKeys(tools, buttons.toggle);
  mirror.subscribe(draw);
  mirror.hear(() => {
    if (root.hasAttribute("data-crossing") && !across()) draw();
  });
  draw();
}
