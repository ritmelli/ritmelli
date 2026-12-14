/**
 * The ambient behind every page: the cover of the track on the deck, warped, blurred and dimmed, and the graphite with
 * no track, or with a cover that does not load. A cover that did not load loads again at each new rev of the state: the
 * stream sends the newest state only, so a new play of the track on the deck can reach the page as a state equal to the
 * one before but for its rev. So its host coming back brings it back at the next play at the latest, and a cover that
 * loaded never loads again. A light cover takes the light ceiling. A cover that loads without CORS cannot be measured:
 * it counts as dark on the pc, where the vignette keeps the text readable, and as light on the phone, where a dark
 * cover stays near full light.
 * A new cover takes the place of the one before, which fades out over it. While the tracks cross, in the overlap of a
 * transition, the cover coming in lights up over the one going out along the crossfader, at LEAST_CROSSED at least on
 * the pc and from nothing on the phone; a plan kept after the overlap, as on a lap of Repeat, crosses nothing. The one
 * going out is the cover of the track on air in the last state before a new plan of the transition, kept at each state,
 * as two states can come in one frame; with none seen, as when the page opens during the overlap, it is the cover of
 * the last track of the history.
 * It mounts itself when ui/src/main.js imports it, before the texts load and so before the first state can come. The
 * section says the state in data-state, cover or graphite, and data-crossing, and each cover layer in data-light. It
 * draws at most once a frame, and never while the page is hidden.
 */

import { mirror } from "../../mirror.js";
import { crossed, position, since } from "../deck/air.js";
import { luminance, sampled } from "./tone.js";

/** @typedef {{element: HTMLElement, src: string | null}} Layer */
/** @typedef {{failed: boolean, luma: number | null}} Tone */

/** From this mean luma a cover is light, and takes the light ceiling. */
const LIGHT_FROM = 0.6;
/** The least opacity of the cover coming in while the tracks cross. */
const LEAST_CROSSED = 0.25;
const FLUID = `<svg width="0" height="0"><filter id="ambient-fluid" x="-15%" y="-15%" width="130%" height="130%"
color-interpolation-filters="sRGB"><feTurbulence type="fractalNoise" baseFrequency="0.0042 0.0052" numOctaves="2"
seed="11" result="noise"/><feDisplacementMap in="SourceGraphic" in2="noise" scale="155" xChannelSelector="R"
yChannelSelector="G" result="warped"/><feGaussianBlur in="warped" stdDeviation="20" edgeMode="duplicate"
result="soft"/><feComponentTransfer in="soft"><feFuncR type="linear" slope="1.02" intercept="0.032"/><feFuncG
type="linear" slope="1.02" intercept="0.032"/><feFuncB type="linear" slope="1.02" intercept="0.032"/>
</feComponentTransfer></filter></svg>`;

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

const root = Object.assign(document.createElement("section"), { id: "ambient" });
root.setAttribute("aria-hidden", "true");
root.innerHTML = `${FLUID}<div class="cover under"></div><div class="cover over"></div><div class="vignette"></div>`;
document.body.prepend(root);
/** @type {Layer[]} */
const [under, over] = Array.from(root.querySelectorAll(".cover"), (element) => ({
  element: /** @type {HTMLElement} */ (element),
  src: null,
}));
/** @type {Map<string, Tone>} */
const tones = new Map();
let frame = 0;
let plan = "null";
let rev = -1;
/** @type {{thumb: string | null} | null} */
let seen = null;
/** @type {{thumb: string | null} | null} */
let left = null;

function schedule() {
  if (!frame) frame = requestAnimationFrame(paint);
}

/** @param {string} src */
function toned(src) {
  const known = tones.get(src);
  if (known) return known;
  /** @type {Tone} */
  const tone = { failed: false, luma: null };
  tones.set(src, tone);
  const picture = new Image();
  picture.onerror = () => {
    tone.failed = true;
    schedule();
  };
  picture.src = src;
  sampled(src).then((pixels) => {
    tone.luma = pixels === null ? null : luminance(pixels);
    schedule();
  });
  return tone;
}

/** @param {string | null} src */
function light(src) {
  if (src === null) return false;
  const { luma } = toned(src);
  return luma === null ? mirror.role === "phone" : luma >= LIGHT_FROM;
}

/**
 * @param {Layer} layer
 * @param {string | null} src
 */
function show(layer, src) {
  if (layer.src !== src) layer.element.style.backgroundImage = src === null ? "" : `url(${JSON.stringify(src)})`;
  layer.src = src;
  layer.element.toggleAttribute("data-light", light(src));
}

function paint() {
  frame = 0;
  const { playback, queue, transition } = mirror.state;
  const thumb = playback?.track?.thumb ?? null;
  const cover = thumb !== null && !toned(thumb).failed ? thumb : null;
  const done = transition?.stage === "overlap" ? transition.done : null;
  const share = cover !== null && done ? crossed(done, since(done, position(mirror))) : null;
  const lit = root.dataset.state === "cover" && !root.hasAttribute("data-crossing");
  root.dataset.state = cover === null ? "graphite" : "cover";
  root.toggleAttribute("data-crossing", share !== null);
  if (share !== null) {
    show(under, left ? left.thumb : (queue?.history.at(-1)?.thumb ?? null));
    show(over, cover);
    over.element.style.opacity = String(mirror.role === "phone" ? share : Math.max(LEAST_CROSSED, share));
    return;
  }
  if (lit && cover !== null && under.src !== cover) {
    show(over, under.src);
    over.element.style.transition = "none";
    over.element.style.opacity = "1";
    void getComputedStyle(over.element).opacity;
    over.element.style.removeProperty("transition");
  }
  over.element.style.removeProperty("opacity");
  if (cover !== null) show(under, cover);
}

function changed() {
  const { playback, transition } = mirror.state;
  const thumb = playback?.track?.thumb ?? null;
  if (thumb !== null && mirror.rev !== rev && tones.get(thumb)?.failed) {
    tones.delete(thumb);
    for (const layer of [under, over]) if (layer.src === thumb) show(layer, null);
  }
  rev = mirror.rev;
  const now = JSON.stringify(transition?.done ?? null);
  if (now !== plan) left = seen;
  plan = now;
  seen = playback?.track ? { thumb } : null;
  schedule();
}

mirror.subscribe(changed);
mirror.hear(() => {
  if (root.hasAttribute("data-crossing")) schedule();
});
changed();
