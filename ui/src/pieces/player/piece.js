import { bolded } from "../bold.js";
import { cover, whole } from "../cover.js";
import { crossing, outgoing } from "../deck/air.js";
import { pageKeys } from "../deck/keys.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { bpmText, speedText, tempoOf } from "../tempo.js";
import { splitTitle } from "../title.js";

/** @import { PlaybackTrack } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const NAMES = '<strong class="title"></strong><span class="artist"></span>';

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
 * Crossing now, and the tempo of the beat with the speed the track coming in starts at when the plan knows it. Over the
 * room of the cover, the song and the artist, which keep it unseen, it shows both covers side by side, the one going out
 * smaller and dimmed, each over its song cut before " (" and its artist, so the transport stays where it is when they
 * start and stop crossing. The one going out is the `outgoing` track of deck/air.js, as on the ambient. While they
 * cross, each meter asks whether they still do.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { mirror, t } = tools;
  root.innerHTML = `<div class="crossing"><p class="status"></p>
<div class="covers"><div class="a"></div><div class="b"></div></div>
<div class="names"><div class="a">${NAMES}</div><div class="b">${NAMES}</div></div></div>
<div class="art"></div><h2 class="title"></h2>
<p class="sub"><span></span><span class="bpm"></span></p>
<div class="buttons"><button class="previous" type="button">${icon("previous")}</button>
<button class="toggle" type="button">${icon("play")}${icon("pause")}</button>
<button class="next" type="button">${icon("next")}</button></div>`;
  /** @param {string} selector */
  const part = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const parts = [".art", ":scope > .title", ".sub > span", ".bpm", ".status", ".crossing", ".buttons"];
  const [art, title, artist, tempo, status, over, keys] = parts.map(part);
  const buttons = transport(root, tools);
  /** @type {WeakMap<HTMLElement, string>} */
  const drawn = new WeakMap();
  let room = 0;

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
   * its own parts when they need more, and with no room of its own in the column.
   */
  function fit() {
    if (!root.hasAttribute("data-crossing")) return;
    room += keys.offsetTop - over.offsetTop - over.offsetHeight;
    over.style.setProperty("--room", `${room}px`);
  }

  function draw() {
    const track = mirror.state.playback?.track;
    const going = outgoing(mirror);
    const done = crossing(mirror)?.plan;
    root.toggleAttribute("data-crossing", Boolean(done));
    if (done) {
      const [matched, speed] = [done.grid_out?.bpm, speedText(done.speed - 1)];
      const pace = matched ? ` · ${t("player.bpm", { bpm: bpmText(matched) })}${speed && ` (${speed})`}` : "";
      status.replaceChildren(...bolded(t(done.beat ? "player.crossing_sync" : "player.crossing_fade")), pace);
      show("a", going);
      show("b", track);
    }
    const name = named(track);
    const bpm = tempoOf(track);
    title.textContent = name?.song ?? "";
    artist.textContent = name?.artist ?? "";
    tempo.textContent = bpm ? t("player.bpm", { bpm: bpmText(bpm) }) : "";
    picture(art, track);
    buttons.draw();
    fit();
  }

  pageKeys(tools, buttons.toggle);
  mirror.subscribe(draw);
  mirror.hear(() => {
    if (root.hasAttribute("data-crossing") && !crossing(mirror)) draw();
  });
  const watch = new ResizeObserver(fit);
  for (const each of root.children) if (each !== over) watch.observe(each);
  draw();
}
