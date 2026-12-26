import { pictured } from "./pictured.js";

/** @typedef {{readonly ref: string, readonly title: string, readonly thumb: string | null}} Covered */
/** @typedef {{src: string, cut: string}} Picture */

const COLORS = [
  ["#F3A73C", "#2A1812", "#23382E"],
  ["#23382E", "#EEE3CF", "#F3A73C"],
  ["#5E1C25", "#EEE3CF", "#F3A73C"],
  ["#CFC7B8", "#2A1812", "#5E1C25"],
  ["#1E4A52", "#EEE3CF", "#F3A73C"],
];
const YOUTUBE_PICTURE = /^https:\/\/i\.ytimg\.com\/vi\/([^/]+)\//;
const SIZES = ["maxresdefault", "sddefault", "hqdefault", "mqdefault"];
const PLACEHOLDER_PX = 120;
const MEASURED_PX = 160;
const SAME_COLOR = 36;
const LEAST_ROWS = 0.04;
const LEAST_COLUMNS = 0.06;
const MOST_BANDS = 0.8;
/** A browser with no Segmenter, as Firefox before 125, shows the first code point. */
const segmenter = "Segmenter" in Intl ? new Intl.Segmenter() : null;
/** @type {Map<string, Picture | Set<HTMLImageElement>>} */
const pictures = new Map();

document.head.append(
  Object.assign(document.createElement("link"), { rel: "stylesheet", href: new URL("cover.css", import.meta.url).href }),
);

/** @param {string} text */
function hashed(text) {
  let hash = 2166136261;
  for (const sign of text) hash = Math.imul(hash ^ (sign.codePointAt(0) ?? 0), 16777619);
  return hash >>> 0;
}

/**
 * The colors of the cover drawn for a track with no picture, picked by the id in its ref, as v0.7.0 picked them.
 * @param {string} ref
 */
export function coverColors(ref) {
  const hash = hashed(ref.slice(ref.indexOf(":") + 1));
  return { hash, colors: COLORS[hash % COLORS.length] };
}

/**
 * @param {string} className
 * @param {number} size
 * @param {number} left
 * @param {number} top
 */
function ball(className, size, left, top) {
  const made = Object.assign(document.createElement("span"), { className });
  made.style.cssText = `width:${size}cqw;height:${size}cqw;left:${left}cqw;top:${top}cqw`;
  return made;
}

/**
 * @param {number} hash
 * @param {string} dot
 * @param {string} title
 */
function drawn(hash, dot, title) {
  const size = 28 + ((hash >> 4) % 10);
  const left = 50 + ((hash >> 8) % (43 - size));
  const top = 8 + ((hash >> 12) % 8);
  const ring = Math.round(size * 0.82);
  const full = ball("ball", size, left, top);
  full.style.background = dot;
  const name = Object.assign(document.createElement("span"), { className: "name", textContent: title });
  return [full, ball("ring", ring, left - ring * 0.55, top + size * 0.38), name];
}

/**
 * @param {Covered} track
 * @param {boolean} short
 */
export function cover(track, short) {
  const box = Object.assign(document.createElement("span"), { className: "cover" });
  const lettered = () => {
    const { hash, colors: [back, front, dot] } = coverColors(track.ref);
    const title = track.title.trim();
    Object.assign(box.style, { background: back, color: front });
    const first = (segmenter ? segmenter.segment(title).containing(0)?.segment : [...title][0]) ?? "";
    box.replaceChildren(...(short ? [first.toUpperCase()] : drawn(hash, dot, title)));
  };
  const src = track.thumb && pictured(track.thumb);
  if (!src) {
    lettered();
    return box;
  }
  const image = Object.assign(new Image(), { alt: "", decoding: "async", referrerPolicy: "no-referrer" });
  image.addEventListener("error", lettered, { once: true });
  image.src = src;
  box.append(image);
  return box;
}

/**
 * Draws the cover of a track in `place`, again only when the track, its picture or its title changed. A big one takes
 * the biggest picture YouTube has.
 * @param {HTMLElement} place
 * @param {Covered} track
 * @param {boolean} small
 */
export function picture(place, track, small) {
  const drawn = JSON.stringify([track.ref, track.thumb, track.title]);
  if (place.dataset.drawn === drawn) return;
  place.dataset.drawn = drawn;
  place.replaceChildren(cover(track, small));
  const img = place.querySelector("img");
  const id = YOUTUBE_PICTURE.exec(track.thumb ?? "")?.[1];
  if (img && id && !small) whole(img, id);
}

/**
 * The bands YouTube puts around the picture of a video, as an inset that cuts them: the rows, then the columns, of the
 * color of the middle of their edge. A band under 4% of the height is no band. The side bands are cut only when both
 * reach 6% of the width. Bands that would cut more than 80% stay.
 * @param {HTMLImageElement} picture
 */
function bands(picture) {
  const w = MEASURED_PX;
  const h = Math.round((w * picture.naturalHeight) / picture.naturalWidth);
  const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
  const pen = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d", { willReadFrequently: true }));
  pen.drawImage(picture, 0, 0, w, h);
  const { data } = pen.getImageData(0, 0, w, h);
  /** @type {(x: number, y: number) => number} */
  const at = (x, y) => (y * w + x) * 4;
  /** @type {(i: number, ref: number) => boolean} */
  const same = (i, ref) =>
    Math.abs(data[i] - data[ref]) + Math.abs(data[i + 1] - data[ref + 1]) + Math.abs(data[i + 2] - data[ref + 2]) <= SAME_COLOR;
  /** @type {(y: number, ref: number) => boolean} */
  const row = (y, ref) => {
    for (let x = 0; x < w; x += 2) if (!same(at(x, y), ref)) return false;
    return true;
  };
  let [top, bottom, left, right] = [0, 0, 0, 0];
  while (top < h / 2 && row(top, at(w >> 1, 0))) top++;
  while (bottom < h / 2 && row(h - 1 - bottom, at(w >> 1, h - 1))) bottom++;
  if (top < h * LEAST_ROWS) top = 0;
  if (bottom < h * LEAST_ROWS) bottom = 0;
  if (top + bottom > h * MOST_BANDS) top = bottom = 0;
  const middle = (top + h - bottom) >> 1;
  /** @type {(x: number, ref: number) => boolean} */
  const column = (x, ref) => {
    for (let y = top; y < h - bottom; y += 2) if (!same(at(x, y), ref)) return false;
    return true;
  };
  while (left < w / 2 && column(left, at(0, middle))) left++;
  while (right < w / 2 && column(w - 1 - right, at(w - 1, middle))) right++;
  if (left < w * LEAST_COLUMNS || right < w * LEAST_COLUMNS || left + right > w * MOST_BANDS) left = right = 0;
  /** @type {(n: number, of: number) => string} */
  const share = (n, of) => (n ? `${(((n + 1) / of) * 100).toFixed(2)}%` : "0");
  return top || bottom || left || right ? `inset(${share(top, h)} ${share(right, w)} ${share(bottom, h)} ${share(left, w)})` : "";
}

/**
 * @param {HTMLImageElement} img
 * @param {Picture} picture
 */
function shown(img, picture) {
  if (picture.src && img.src !== picture.src) {
    img.removeAttribute("src");
    Object.assign(img, { crossOrigin: "anonymous", src: picture.src });
  }
  img.style.setProperty("object-view-box", picture.cut);
}

/**
 * A big cover, the hero's, where the small picture YouTube gives a track blurs: it takes the biggest picture YouTube
 * has, loaded once a video, with CORS so its bands can be measured and cut.
 * @param {HTMLImageElement} img
 * @param {string} id the id of the video, from the address the track gives and not from the one the page loads
 */
function whole(img, id) {
  const known = pictures.get(id);
  if (known instanceof Set) {
    known.add(img);
    return;
  }
  if (known) return shown(img, known);
  const waiting = new Set([img]);
  pictures.set(id, waiting);
  /** @type {(sizes: string[]) => void} */
  const tried = ([size, ...rest]) => {
    const probe = Object.assign(new Image(), { crossOrigin: "anonymous", referrerPolicy: "no-referrer" });
    probe.onload = () => {
      if (probe.naturalWidth <= PLACEHOLDER_PX && rest.length) return tried(rest);
      const found = { src: probe.src, cut: bands(probe) };
      pictures.set(id, found);
      for (const each of waiting) if (each.isConnected) shown(each, found);
    };
    probe.onerror = () => (rest.length ? tried(rest) : pictures.set(id, { src: "", cut: "" }));
    probe.src = pictured(`https://i.ytimg.com/vi/${id}/${size}.jpg`) ?? "";
  };
  tried(SIZES);
}
