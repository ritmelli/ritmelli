/**
 * The tone of a cover: a sample of its pixels, how light they are, and the color that stands out on it.
 */

import { pictured } from "../pictured.js";

const SIDE = 16;
const LUMA = [0.2126, 0.7152, 0.0722];
/** A pixel whose channels differ by less than this, of 255, is near gray, black or white, and has no hue. */
const GRAY = 38;
/** The pixels within this many degrees of a hue count for it. */
const NEAR = 15;
/** Two hues at least this many degrees apart tell two covers apart. */
const APART = 45;
/** @type {Map<string, Promise<Uint8ClampedArray | null>>} */
const samples = new Map();

/**
 * The pixels of a picture drawn at 16 x 16, as RGBA, read once an address, and again after it did not load. The picture
 * loads with CORS, so a canvas can read it: null when it does not load, which is also what a server that sends no CORS
 * header gives.
 * @param {string} src the address the track gives, before pictured
 */
export function sampled(src) {
  const known = samples.get(src);
  if (known) return known;
  /** @type {Promise<Uint8ClampedArray | null>} */
  const sample = new Promise((done) => {
    const picture = Object.assign(new Image(), { crossOrigin: "anonymous", referrerPolicy: "no-referrer" });
    picture.onload = () => {
      const canvas = Object.assign(document.createElement("canvas"), { width: SIDE, height: SIDE });
      const pen = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
      pen.drawImage(picture, 0, 0, SIDE, SIDE);
      done(pen.getImageData(0, 0, SIDE, SIDE).data);
    };
    picture.onerror = () => {
      samples.delete(src);
      done(null);
    };
    picture.src = pictured(src) ?? "";
  });
  samples.set(src, sample);
  return sample;
}

/**
 * The mean luma of RGBA pixels, from 0 for black to 1 for white.
 * @param {Uint8ClampedArray} pixels
 */
export function luminance(pixels) {
  let sum = 0;
  for (let i = 0; i < pixels.length; i += 4) {
    sum += LUMA[0] * pixels[i] + LUMA[1] * pixels[i + 1] + LUMA[2] * pixels[i + 2];
  }
  return sum / (255 * (pixels.length / 4));
}

/**
 * The degrees between two hues, from 0 to 180.
 * @param {number} a
 * @param {number} b
 */
function distance(a, b) {
  return Math.abs(((a - b + 540) % 360) - 180);
}

/**
 * The hue of the pixel whose neighbours within NEAR degrees add up to the most chroma, or null with no pixel.
 * @param {[number, number][]} colored the hue and the chroma of each pixel
 */
function lead(colored) {
  /** @type {number | null} */
  let found = null;
  let most = 0;
  for (const [hue] of colored) {
    const weight = colored.reduce((sum, [other, chroma]) => (distance(hue, other) <= NEAR ? sum + chroma : sum), 0);
    if (weight > most) [found, most] = [hue, weight];
  }
  return found;
}

/**
 * The hue of the color that stands out most in RGBA pixels, in degrees, or null when no pixel has a hue. With from,
 * that hue when it is at least APART degrees from from, and else the same among the pixels at least APART degrees from
 * it: the second color of the cover.
 * @param {Uint8ClampedArray} pixels
 * @param {number | null} [from]
 */
export function accent(pixels, from = null) {
  /** @type {[number, number][]} */
  const colored = [];
  for (let i = 0; i < pixels.length; i += 4) {
    const [r, g, b] = [pixels[i], pixels[i + 1], pixels[i + 2]];
    const top = Math.max(r, g, b);
    const chroma = top - Math.min(r, g, b);
    if (chroma < GRAY) continue;
    const turn = top === r ? (g - b) / chroma : top === g ? (b - r) / chroma + 2 : (r - g) / chroma + 4;
    colored.push([(turn * 60 + 360) % 360, chroma]);
  }
  const first = lead(colored);
  if (from === null || first === null || distance(first, from) >= APART) return first;
  return lead(colored.filter(([hue]) => distance(hue, from) >= APART));
}
