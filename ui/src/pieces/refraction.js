/**
 * The refraction of a glass, in Chromium only (Edge, Chrome, WebView2, Chrome on Android): a layer at the start of the
 * glass, under its content, blurs the page behind it and bends it along its bezel through an SVG filter, whose
 * displacement map is drawn again for each size of the glass. Elsewhere the glass keeps the plain blur of its tier:
 * Safari takes url() in backdrop-filter and draws nothing, so no @supports tells them apart.
 */

const SVG = "http://www.w3.org/2000/svg";
const LUMA = ".2126 .7152 .0722 0 0 ".repeat(3) + "0 0 0 1 0";
const CHANNELS = ["R", "G", "B"];
const GAINS = CHANNELS.map((c) => `<feFunc${c} type="table" tableValues="1 1 .86 .73 .61 .525 .47 .42 .38"/>`).join("");
/**
 * The light of a panel: one gain for the three channels, by the brightness of the page it bends, so a bright cover
 * dims more than a dark one and keeps its hues, then a lift.
 */
const WEIGHED = `<feComponentTransfer in="bent" result="opaque"><feFuncA type="linear" slope="0" intercept="1"/></feComponentTransfer>
<feColorMatrix in="opaque" type="matrix" values="${LUMA}" result="luma"/>
<feComponentTransfer in="luma" result="gain">${GAINS}</feComponentTransfer>
<feComposite in="opaque" in2="gain" operator="arithmetic" k1="1.07" k4="0.049"/>`;
const LIFTS = CHANNELS.map((c) => `<feFunc${c} type="linear" slope="1.15" intercept="0.06"/>`).join("");
/** The light of a pill: each channel of what it bends a little brighter. */
const LIFTED = `<feComponentTransfer in="bent">${LIFTS}</feComponentTransfer>`;
/**
 * The optics of each kind of glass: the blur, the bend, the width of the bezel, and the light of what it bends. A pill
 * takes the bezel of the pills of the approved prototype, which are 36 px high, and a bend of 1.4 times it.
 */
const KINDS = {
  floating: { blur: 23, scale: 20, bezel: 28, light: WEIGHED },
  anchored: { blur: 13, scale: 20, bezel: 28, light: WEIGHED },
  pill: { blur: 1.6, scale: 15.4, bezel: 11, light: LIFTED },
};
const filters = document.createElementNS(SVG, "svg");
filters.setAttribute("aria-hidden", "true");
filters.setAttribute("width", "0");
filters.setAttribute("height", "0");
let made = 0;

/**
 * The red and the green of each point say how far the page behind it moves, from 128, which is not at all: only within
 * the bezel of the rounded box, toward its inside, the more the nearer its edge.
 * @param {number} w
 * @param {number} h
 * @param {number} r
 * @param {number} bezel
 */
function displacementMap(w, h, r, bezel) {
  const canvas = Object.assign(document.createElement("canvas"), { width: w, height: h });
  const pen = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  const image = pen.createImageData(w, h);
  const bx = w / 2 - r;
  const by = h / 2 - r;
  for (let y = 0; y < h; y++) {
    const py = y + 0.5 - h / 2;
    for (let x = 0; x < w; x++) {
      const px = x + 0.5 - w / 2;
      const qx = Math.abs(px) - bx;
      const qy = Math.abs(py) - by;
      let inside = r - qy;
      let nx = 0;
      let ny = Math.sign(py);
      if (qx > 0 && qy > 0) {
        const len = Math.hypot(qx, qy);
        inside = r - len;
        nx = (qx / len) * Math.sign(px);
        ny = (qy / len) * Math.sign(py);
      } else if (qx > qy) {
        inside = r - qx;
        nx = Math.sign(px);
        ny = 0;
      }
      const slope = inside >= 0 && inside < bezel ? Math.pow(1 - inside / bezel, 1.85) : 0;
      const at = (y * w + x) * 4;
      image.data[at] = Math.round(128 - nx * slope * 127);
      image.data[at + 1] = Math.round(128 - ny * slope * 127);
      image.data[at + 2] = 128;
      image.data[at + 3] = 255;
    }
  }
  pen.putImageData(image, 0, 0);
  return canvas.toDataURL("image/png");
}

/**
 * Gives the glass its refraction, with the optics of its kind. The layer is a span.refraction that glass.css places
 * over the whole glass, so the glass must be positioned.
 * @param {HTMLElement} surface
 * @param {keyof typeof KINDS} kind
 */
export function refract(surface, kind) {
  if (!("chrome" in window)) return;
  const { blur, scale, bezel, light } = KINDS[kind];
  const id = `refraction-${++made}`;
  document.documentElement.dataset.refraction = "";
  document.body.append(filters);
  filters.insertAdjacentHTML(
    "beforeend",
    `<filter id="${id}" x="0" y="0" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB">
<feGaussianBlur in="SourceGraphic" stdDeviation="${blur}" edgeMode="duplicate" result="blurred"/>
<feImage x="0" y="0" preserveAspectRatio="none" result="map"/>
<feDisplacementMap in="blurred" in2="map" scale="${scale}" xChannelSelector="R" yChannelSelector="G" result="bent"/>
${light}
</filter>`,
  );
  const filter = /** @type {SVGFilterElement} */ (filters.lastElementChild);
  const map = /** @type {SVGFEImageElement} */ (filter.querySelector("feImage"));
  const layer = Object.assign(document.createElement("span"), { className: "refraction" });
  layer.setAttribute("aria-hidden", "true");
  layer.style.backdropFilter = `url(#${id})`;
  surface.prepend(layer);
  new ResizeObserver(() => {
    const { offsetWidth: w, offsetHeight: h } = surface;
    if (!w) return;
    const radius = Math.min(h / 2, parseFloat(getComputedStyle(surface).borderTopLeftRadius));
    for (const node of [filter, map]) {
      node.setAttribute("width", String(w));
      node.setAttribute("height", String(h));
    }
    map.setAttribute("href", displacementMap(w, h, radius, bezel));
  }).observe(surface, { box: "border-box" });
}
