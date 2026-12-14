/**
 * The refraction of a glass, in Chromium only (Edge, Chrome, WebView2, Chrome on Android): a layer at the start of the
 * glass, under its content, blurs the page behind it and bends it along its bezel through an SVG filter, whose
 * displacement map is drawn again for each size of the glass. Elsewhere the glass keeps the plain blur of its sheet:
 * Safari takes url() in backdrop-filter and draws nothing, so no @supports tells them apart. A droplet, the thumb of a
 * slider of glass, has no blur: in Chromium its dome bends the page under it.
 */

const SVG = "http://www.w3.org/2000/svg";
const LUMA = ".2126 .7152 .0722 0 0 ".repeat(3) + "0 0 0 1 0";
const CHANNELS = ["R", "G", "B"];
const PANEL_GAINS = "1 1 .86 .73 .61 .525 .47 .42 .38";
/**
 * The light of a panel: one gain for the three channels by the brightness of the page it bends, along `gains`, so a
 * bright cover dims more than a dark one and keeps its hues, then a lift.
 * @param {string} gains
 * @param {number} lift
 */
const weighed = (gains, lift) => `<feComponentTransfer in="bent" result="opaque"><feFuncA type="linear" slope="0" intercept="1"/></feComponentTransfer>
<feColorMatrix in="opaque" type="matrix" values="${LUMA}" result="luma"/>
<feComponentTransfer in="luma" result="gain">${CHANNELS.map((c) => `<feFunc${c} type="table" tableValues="${gains}"/>`).join("")}</feComponentTransfer>
<feComposite in="opaque" in2="gain" operator="arithmetic" k1="1.07" k4="${lift}"/>`;
const LIFTS = CHANNELS.map((c) => `<feFunc${c} type="linear" slope="1.12" intercept="0.045"/>`).join("");
/** The light of a circle: each channel of what it bends a little brighter. */
const LIFTED = `<feComponentTransfer in="bent">${LIFTS}</feComponentTransfer>`;
const PILL_LIFTS = CHANNELS.map((c) => `<feFunc${c} type="linear" slope="1.15" intercept="0.06"/>`).join("");
/** The light of a pill: each channel of what it bends a little brighter. */
const PILL_LIFTED = `<feComponentTransfer in="bent">${PILL_LIFTS}</feComponentTransfer>`;
/** The circles of glass of the approved prototype: its round buttons, 58 px across, and its magnifier, 38 px across. */
const CIRCLES = [
  { width: 58, blur: 1.6, scale: 24, bezel: 20 },
  { width: 38, blur: 1.2, scale: 16, bezel: 13 },
];
/**
 * The optics of each kind of glass: the light of what it bends, and at a width the blur, the bend and the width of the
 * bezel. A pill takes the bezel and the bend of the pills of the approved prototype, and a circle those of the circle
 * of the approved prototype nearest its width.
 */
const KINDS = {
  floating: { light: weighed(PANEL_GAINS, 0.049), at: () => ({ blur: 23, scale: 20, bezel: 28 }) },
  anchored: { light: weighed(PANEL_GAINS, 0.049), at: () => ({ blur: 13, scale: 20, bezel: 28 }) },
  raised: { light: weighed("1 1 1 .92 .79 .68 .593 .532 .48", 0.068), at: () => ({ blur: 13, scale: 20, bezel: 28 }) },
  pill: { light: PILL_LIFTED, at: () => ({ blur: 1.6, scale: 15.4, bezel: 11 }) },
  circle: {
    light: LIFTED,
    at: (/** @type {number} */ w) =>
      CIRCLES.reduce((near, each) => (Math.abs(each.width - w) < Math.abs(near.width - w) ? each : near)),
  },
};
/**
 * The scale of the displacement map of a droplet, in px: a channel at 0.5 + d / DROPLET_SCALE moves the page under it
 * by d px. And the points the dome samples in each px.
 */
const DROPLET_SCALE = 8;
const SAMPLES = 4;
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
 * The dome of a droplet, a convex glass that bends the page under it toward its middle, the less the nearer its rim,
 * and the rail of its slider, railHeight tall, seen through that dome. Both are drawn at four points a px, so their
 * curves keep their shape on a screen at a scale of 1.
 * @param {number} w
 * @param {number} h
 * @param {number} railHeight
 */
function dome(w, h, railHeight) {
  const canvas = Object.assign(document.createElement("canvas"), { width: w * SAMPLES, height: h * SAMPLES });
  const pen = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  const map = pen.createImageData(canvas.width, canvas.height);
  const rail = pen.createImageData(canvas.width, canvas.height);
  const unit = (/** @type {number} */ n) => Math.min(1, Math.max(0, n));
  for (let y = 0; y < canvas.height; y++) {
    const py = (y + 0.5) / SAMPLES - h / 2;
    for (let x = 0; x < canvas.width; x++) {
      const px = (x + 0.5) / SAMPLES - w / 2;
      const lift = unit(1 - ((px * 2) / w) ** 2 - ((py * 2) / h) ** 2);
      const dx = -px * 0.36 * lift;
      const dy = -py * 0.76 * lift ** 1.5;
      const at = (y * canvas.width + x) * 4;
      map.data.set([255 * (0.5 + dx / DROPLET_SCALE), 255 * (0.5 + dy / DROPLET_SCALE), 128, 255], at);
      rail.data.set([255, 255, 255, 255 * (0.5 + (railHeight / 2 - Math.abs(py + dy)) / 0.5)], at);
    }
  }
  pen.putImageData(rail, 0, 0);
  const mask = canvas.toDataURL("image/png");
  pen.putImageData(map, 0, 0);
  return { mask, map: canvas.toDataURL("image/png") };
}

/**
 * A filter of its own in the hidden svg of the page, from its steps, with what sizes it and its displacement map to
 * a glass, and its node. A new map takes the place of the old one once it is decoded, with its size, so a glass that
 * changes its size keeps bending the page through the old map meanwhile, where a map still loading would bend none of
 * it and leave the glass black; of two maps asked in a row, only the later one is put.
 * @param {string} steps
 */
function filterOf(steps) {
  const id = `refraction-${++made}`;
  document.body.append(filters);
  filters.insertAdjacentHTML(
    "beforeend",
    `<filter id="${id}" x="0" y="0" filterUnits="userSpaceOnUse" color-interpolation-filters="sRGB">${steps}</filter>`,
  );
  const filter = /** @type {SVGFilterElement} */ (filters.lastElementChild);
  const map = /** @type {SVGFEImageElement} */ (filter.querySelector("feImage"));
  let asked = 0;
  /**
   * @param {number} w
   * @param {number} h
   * @param {string} drawn
   */
  const fit = (w, h, drawn) => {
    const mine = ++asked;
    const put = () => {
      if (mine !== asked) return;
      for (const node of [filter, map]) {
        node.setAttribute("width", String(w));
        node.setAttribute("height", String(h));
      }
      map.setAttribute("href", drawn);
    };
    Object.assign(new Image(), { src: drawn }).decode().then(put, put);
  };
  return { url: `url(#${id})`, fit, node: filter };
}

/**
 * The droplet, the thumb of a slider of glass, gets the rail of its slider, as tall as --rail-height in its sheet, as
 * seen through its dome in --volume-rail, on every engine, since its sheet masks the fill of the thumb with it, and in
 * Chromium the bend of its dome in --refraction, which its sheet gives to its backdrop-filter.
 * @param {HTMLElement} surface
 */
function droplet(surface) {
  const filter =
    "chrome" in window
      ? filterOf(`<feImage x="0" y="0" preserveAspectRatio="none" result="map"/>
<feDisplacementMap in="SourceGraphic" in2="map" scale="${DROPLET_SCALE}" xChannelSelector="R" yChannelSelector="G"/>`)
      : null;
  if (filter) surface.style.setProperty("--refraction", filter.url);
  new ResizeObserver(() => {
    const { offsetWidth: w, offsetHeight: h } = surface;
    if (!w) return;
    const { mask, map } = dome(w, h, parseFloat(getComputedStyle(surface).getPropertyValue("--rail-height")));
    surface.style.setProperty("--volume-rail", `url(${mask})`);
    filter?.fit(w, h, map);
  }).observe(surface);
}

/**
 * Gives the glass its refraction, with the optics of its kind. The layer is a span.refraction that glass.css places
 * over the whole glass, so the glass must be positioned. A glass shown again at the size it had, as a dialog opened
 * again or a tab, keeps its map. A droplet takes its dome instead.
 * @param {HTMLElement} surface
 * @param {keyof typeof KINDS | "droplet"} kind
 */
export function refract(surface, kind) {
  if (kind === "droplet") {
    droplet(surface);
    return;
  }
  if (!("chrome" in window)) return;
  const { light, at } = KINDS[kind];
  document.documentElement.dataset.refraction = "";
  const filter = filterOf(`
<feGaussianBlur in="SourceGraphic" edgeMode="duplicate" result="blurred"/>
<feImage x="0" y="0" preserveAspectRatio="none" result="map"/>
<feDisplacementMap in="blurred" in2="map" xChannelSelector="R" yChannelSelector="G" result="bent"/>
${light}
`);
  const blurred = /** @type {SVGFEGaussianBlurElement} */ (filter.node.querySelector("feGaussianBlur"));
  const bent = /** @type {SVGFEDisplacementMapElement} */ (filter.node.querySelector("feDisplacementMap"));
  const layer = Object.assign(document.createElement("span"), { className: "refraction" });
  layer.setAttribute("aria-hidden", "true");
  layer.style.backdropFilter = filter.url;
  surface.prepend(layer);
  let drawnAt = "";
  new ResizeObserver(() => {
    const { offsetWidth: w, offsetHeight: h } = surface;
    const radius = Math.min(h / 2, parseFloat(getComputedStyle(surface).borderTopLeftRadius));
    if (!w || drawnAt === `${w} ${h} ${radius}`) return;
    drawnAt = `${w} ${h} ${radius}`;
    const { blur, scale, bezel } = at(w);
    blurred.setAttribute("stdDeviation", String(blur));
    bent.setAttribute("scale", String(scale));
    filter.fit(w, h, displacementMap(w, h, radius, bezel));
  }).observe(surface, { box: "border-box" });
}
