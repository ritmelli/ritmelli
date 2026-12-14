/**
 * The tone of a cover: a sample of its pixels, and how light they are.
 */

const SIDE = 16;
const LUMA = [0.2126, 0.7152, 0.0722];
/** @type {Map<string, Promise<Uint8ClampedArray | null>>} */
const samples = new Map();

/**
 * The pixels of a picture drawn at 16 x 16, as RGBA, read once an address, and again after it did not load. The picture
 * loads with CORS, so a canvas can read it: null when it does not load, which is also what a server that sends no CORS
 * header gives.
 * @param {string} src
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
    picture.src = src;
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
