/**
 * The ambient behind every page: the cover of the track on the deck, warped, blurred and dimmed, and the graphite with
 * no track, or with a cover that does not load. A cover that did not load loads again at each new rev of the state: the
 * stream sends the newest state only, so a new play of the track on the deck can reach the page as a state equal to the
 * one before but for its rev. So its host coming back brings it back at the next play at the latest, and a cover that
 * loaded never loads again. A light cover takes the light ceiling. A cover that loads without CORS cannot be measured:
 * it counts as dark on the pc, where the vignette keeps the text readable, and as light on the phone, where a dark
 * cover stays near full light. On the phone even a midtone cover can wash out the text, so the brightness falls
 * quickly at first and eases into the light ceiling.
 * A new cover takes the place of the one before, which fades out over it. Around the handover,
 * the colors of the next cover enter from the right on the pc. The phone follows the crossfader.
 * It mounts itself when ui/src/main.js imports it, before the texts load and so before the first state can come. The
 * section says the state in data-state, cover or graphite, and data-crossing. The ambient
 * draws at most once a frame, and never while the page is hidden.
 */

import { mirror } from "../../mirror.js";
import { liveTransition } from "../deck/air.js";
import { pictured } from "../pictured.js";
import { luminance, sampled } from "./tone.js";

/** @typedef {{element: HTMLElement, src: string | null}} Layer */
/** @typedef {{failed: boolean, luma: number | null}} Tone */

/** The phone dims the cover between these mean lumas. The pc takes the light ceiling only from LIGHT_FROM. */
const DARK_UNTIL = 0.25;
const LIGHT_FROM = 0.6;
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
root.innerHTML = `${FLUID}<div class="cover under"></div><div class="reveal"><div class="cover over"></div></div><div class="vignette"></div>`;
document.body.prepend(root);
const reveal = /** @type {HTMLElement} */ (root.querySelector(".reveal"));
/** @type {Layer[]} */
const [under, over] = Array.from(root.querySelectorAll(".cover"), (element) => ({
  element: /** @type {HTMLElement} */ (element),
  src: null,
}));
/** @type {Map<string, Tone>} */
const tones = new Map();
const liveNow = liveTransition(mirror);
let frame = 0;
let rev = -1;

function schedule() {
  if (!frame) frame = requestAnimationFrame(paint);
}

/** @param {string} src */
function toned(src) {
  const known = tones.get(src);
  if (known) return known;
  const address = pictured(src);
  /** @type {Tone} */
  const tone = { failed: address === null, luma: null };
  tones.set(src, tone);
  if (address === null) return tone;
  const picture = new Image();
  picture.onerror = () => {
    tone.failed = true;
    schedule();
  };
  picture.src = address;
  sampled(src).then((pixels) => {
    tone.luma = pixels === null ? null : luminance(pixels);
    schedule();
  });
  return tone;
}

/**
 * @param {Layer} layer
 * @param {string | null} src
 */
function show(layer, src) {
  if (layer.src !== src) {
    const address = src === null ? null : pictured(src);
    layer.element.style.backgroundImage = address === null ? "" : `url(${JSON.stringify(address)})`;
    layer.src = src;
  }
  const luma = src === null ? 0 : toned(src).luma;
  if (mirror.role === "phone") {
    const dark = (LIGHT_FROM - (luma ?? LIGHT_FROM)) / (LIGHT_FROM - DARK_UNTIL);
    layer.element.style.setProperty("--cover-darkness", String(Math.min(1, Math.max(0, dark)) ** 3));
  } else layer.element.toggleAttribute("data-light", luma !== null && luma >= LIGHT_FROM);
}

function paint() {
  frame = 0;
  const view = liveNow();
  const next = view?.into.thumb;
  const mixing = next && !toned(next).failed ? view : null;
  const thumb = (mixing?.into ?? mirror.state.playback?.track)?.thumb ?? null;
  const cover = thumb !== null && !toned(thumb).failed ? thumb : null;
  const crossing = root.hasAttribute("data-crossing");
  const front = root.hasAttribute("data-front");
  const lit = root.dataset.state === "cover" && !crossing && !front;
  root.dataset.state = cover === null ? "graphite" : "cover";
  root.toggleAttribute("data-crossing", Boolean(mixing));
  // Keep the finished cover on its own surface to avoid filtering it a second time.
  const pc = mirror.role === "pc";
  const keep = pc && !mixing && (crossing || front) && cover !== null && over.src === cover;
  root.toggleAttribute("data-front", keep);
  if (keep) {
    root.style.removeProperty("--blend");
    return;
  }
  if (mixing) {
    const from = mixing.out?.thumb ?? null;
    const changedCovers = under.src !== from || over.src !== cover;
    show(under, from);
    show(over, cover);
    if (pc) {
      root.style.setProperty("--blend", String(mixing.blend));
      // A short track can start the next sweep before the last one leaves. Never slide the new cover backwards.
      if (changedCovers) {
        for (const animation of reveal.getAnimations()) animation.cancel();
      }
    } else over.element.style.opacity = String(mixing.progress);
    return;
  }
  if (pc && (crossing || front)) {
    const finished = front || root.style.getPropertyValue("--blend") === "1";
    root.style.removeProperty("--blend");
    // Stop fades the finished cover to graphite. A cancelled preview must never uncover the next track.
    if (cover === null && finished) show(under, null);
    else if (crossing) show(over, null);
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
  const thumb = mirror.state.playback?.track?.thumb ?? null;
  if (thumb !== null && mirror.rev !== rev && tones.get(thumb)?.failed) {
    tones.delete(thumb);
    for (const layer of [under, over]) if (layer.src === thumb) show(layer, null);
  }
  rev = mirror.rev;
  schedule();
}

mirror.subscribe(changed);
mirror.hear(() => {
  if (root.hasAttribute("data-crossing") || liveNow()) schedule();
});
changed();
