/**
 * The colors of the waveforms of the visor, from the cover of each track. A track takes the hue of the color that stands
 * out most on its cover, in a low, a mid and a high band from dark to light. While two tracks cross, the one coming in
 * takes the color of its cover that stands out most at least 45° from the hue of the one going out: its second color
 * when the first ones of the two covers are near. It turns to its own hue once the overlap has left the visor.
 * A cover with no hue, near gray all over, takes blue, and a track coming in whose cover has no hue far enough takes
 * the hue of the one going out turned by 50°, violet next to blue. A track with no picture, or whose picture gives no
 * sample, as one that does not load, takes the colors of the cover drawn for it. A picture is measured once a page,
 * and until its sample comes the track takes the colors of a cover with no hue.
 */

import { accent, sampled } from "../ambient/tone.js";
import { coverColors } from "../cover.js";

/** @import { Covered } from "../cover.js" */
/** @typedef {readonly [number, number, number]} Color */
/** @typedef {{deck: Color[], next: Color[], gone: Color[], back: Color[]}} Bands */

/** The saturation and the lightness of the low, the mid and the high band. */
const SATURATION = [0.8, 0.9, 0.975];
const LIGHTNESS = [0.351, 0.571, 0.839];
/** The share of a drawn cover, of 12, that its background, its name and its ring, and its ball take. */
const AREA = [10, 1, 1];
/** The hue of a track whose cover has none: blue. */
const BLUE = 215;
/** The turn from the hue of the track going out to the hue of a track coming in whose cover has none far enough. */
const TURN = 50;
/** @type {Map<string, Uint8ClampedArray | null>} */
const samples = new Map();

/**
 * @param {number} hue
 * @returns {Color[]}
 */
function shades(hue) {
  return LIGHTNESS.map((light, band) => {
    const reach = SATURATION[band] * Math.min(light, 1 - light);
    /** @type {(n: number) => number} */
    const channel = (n) => {
      const k = (n + hue / 30) % 12;
      return Math.round(255 * (light - reach * Math.max(-1, Math.min(k - 3, 9 - k, 1))));
    };
    /** @type {Color} */
    const color = [channel(0), channel(8), channel(4)];
    return color;
  });
}

/**
 * The pixels of the cover drawn for a track with no picture, as RGBA: each of its colors by about the share of the
 * cover it takes.
 * @param {string} ref
 */
function drawn(ref) {
  return Uint8ClampedArray.from(
    coverColors(ref).colors.flatMap((hex, i) => {
      const rgba = [1, 3, 5].map((at) => parseInt(hex.slice(at, at + 2), 16)).concat(255);
      return Array.from({ length: AREA[i] }, () => rgba).flat();
    }),
  );
}

/**
 * The pixels of the cover of a track, or null with no track and while the sample of its picture is on the way: ready
 * runs once it comes.
 * @param {Covered | null} track
 * @param {() => void} ready
 */
function pixelsOf(track, ready) {
  if (!track) return null;
  const { ref, thumb } = track;
  if (!thumb) return drawn(ref);
  if (!samples.has(thumb)) {
    samples.set(thumb, null);
    sampled(thumb).then((pixels) => {
      samples.set(thumb, pixels ?? drawn(ref));
      ready();
    });
  }
  return samples.get(thumb) ?? null;
}

/**
 * The bands of the track on the deck alone, of the first of the queue coming in against it, of the track that went out
 * alone, and of the track on the deck coming in against the one that went out.
 * @param {{deck: Covered | null, next: Covered | null, gone: Covered | null}} tracks
 * @param {() => void} ready
 * @returns {Bands}
 */
export function bandsOf({ deck, next, gone }, ready) {
  const [aired, queued, left] = [deck, next, gone].map((track) => pixelsOf(track, ready));
  /** @type {(pixels: Uint8ClampedArray | null, from?: number) => number} */
  const hue = (pixels, from) =>
    (pixels && accent(pixels, from)) ?? (from === undefined ? BLUE : (from + TURN) % 360);
  const [own, went] = [hue(aired), hue(left)];
  return { deck: shades(own), next: shades(hue(queued, own)), gone: shades(went), back: shades(hue(aired, went)) };
}
