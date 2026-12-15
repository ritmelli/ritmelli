/**
 * The pixel engine: what each sheet of ui/src/pixel/sheets/ draws with.
 *
 * A sheet paints a brush: a grid of cells, each one color from rgb(), and each shown CELL px wide and high.
 * paint(host, sheet) lays a canvas on the host, of as many whole cells as fit in it, runs the sheet on a clear brush
 * and shows the cells with no smoothing. Then the canvas has data-drawn.
 * The canvas takes no click and screen readers skip it: the real elements of the piece stay under it, with the click,
 * the focus, the state and the text. No sheet makes them transparent once the canvas has data-drawn, and none
 * positions the host, at whose top left corner the canvas is to sit, since the deck piece has no piece.css.
 * A sheet measures the parts of its piece with boxOf, in the px of the page as laid out, before the scale of the desk.
 * Paint again when what the sheet shows changes. The engine paints again by itself when the host changes size, and
 * when the browser gives the canvas back blank: on contextrestored, and when the page shows again with no color in
 * the first cell the last paint colored, as after a long time hidden, with no event.
 * paint(host, null) takes the canvas off the host until the next paint.
 */

/** @typedef {{cells: Uint32Array<ArrayBuffer>, width: number, height: number}} Brush */
/** @typedef {(brush: Brush) => void} Sheet */

export const CELL = 2;
const CANVAS = "position: absolute; left: 0; top: 0; pointer-events: none; image-rendering: pixelated";

/**
 * The scale of the desk and where its corner sits in the window: 1 at 0, 0, as no layout scales the desk.
 */
export const scale = { factor: 1, left: 0, top: 0 };

/**
 * The box of an element in the px of the page as laid out, from the corner of the scaled desk, as rectP of v0.7.0.
 * @param {Element} element
 */
export function boxOf(element) {
  const { left, top, width, height } = element.getBoundingClientRect(), { factor } = scale;
  return new DOMRect((left - scale.left) / factor, (top - scale.top) / factor, width / factor, height / factor);
}

/**
 * @param {number} r
 * @param {number} g
 * @param {number} b
 * @param {number} [a]
 */
export const rgb = (r, g, b, a = 255) => ((a << 24) | (b << 16) | (g << 8) | r) >>> 0;

export const OUTLINE = rgb(26, 11, 4);
export const OUTLINE_SOFT = rgb(46, 20, 9);
export const SHADOW = rgb(30, 12, 4, 110);
export const SHADOW_SOFT = rgb(30, 12, 4, 80);
export const INK = rgb(42, 24, 18);
export const CREAM = { base: rgb(239, 230, 213), light: rgb(252, 247, 236), shade: rgb(206, 192, 168) };
export const PLATE = {
  base: rgb(227, 220, 205),
  grain: rgb(223, 216, 201),
  scratch: rgb(220, 213, 197),
  scratchLight: rgb(231, 225, 212),
  light: rgb(244, 239, 228),
  shade: rgb(196, 187, 170),
};
export const WOOD = [
  rgb(248, 190, 140),
  rgb(234, 146, 92),
  rgb(206, 116, 68),
  rgb(184, 94, 52),
  rgb(166, 82, 44),
  rgb(150, 70, 38),
  rgb(142, 67, 35),
  rgb(134, 64, 33),
  rgb(120, 52, 26),
];

/**
 * @param {Brush} brush
 * @param {number} x
 * @param {number} y
 * @param {number} color
 */
export function dot(brush, x, y, color) {
  const column = x | 0, row = y | 0;
  if (column < 0 || row < 0 || column >= brush.width || row >= brush.height) return;
  const at = row * brush.width + column, under = brush.cells[at], alpha = color >>> 24;
  if (alpha === 255 || !(under >>> 24)) {
    brush.cells[at] = color;
    return;
  }
  const k = alpha / 255;
  /** @param {number} shift */
  const blend = (shift) => (((color >> shift) & 255) * k + ((under >> shift) & 255) * (1 - k)) | 0;
  brush.cells[at] = rgb(blend(0), blend(8), blend(16), Math.max(under >>> 24, alpha));
}

/** @type {WeakMap<HTMLElement, (sheet: Sheet | null) => void>} */
const painters = new WeakMap();
const probe = /** @type {CanvasRenderingContext2D} */ (
  Object.assign(document.createElement("canvas"), { width: 1, height: 1 }).getContext("2d", { willReadFrequently: true })
);

/**
 * @param {HTMLCanvasElement} canvas
 * @param {number} cell
 */
function blank(canvas, cell) {
  probe.clearRect(0, 0, 1, 1);
  probe.drawImage(canvas, cell % canvas.width, Math.floor(cell / canvas.width), 1, 1, 0, 0, 1, 1);
  return !probe.getImageData(0, 0, 1, 1).data[3];
}

/**
 * @param {HTMLElement} host
 * @param {Sheet | null} sheet
 */
export function paint(host, sheet) {
  const painter = painters.get(host) ?? painterOf(host);
  painters.set(host, painter);
  painter(sheet);
}

/** @param {HTMLElement} host */
function painterOf(host) {
  const canvas = Object.assign(document.createElement("canvas"), { width: 0, height: 0 });
  canvas.setAttribute("aria-hidden", "true");
  canvas.style.cssText = CANVAS;
  const ctx = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  /** @type {Sheet | null} */
  let sheet = null;
  const size = () => [Math.floor(host.clientWidth / CELL), Math.floor(host.clientHeight / CELL)];
  let colored = -1;
  const draw = () => {
    const [width, height] = size();
    colored = -1;
    if (!sheet) {
      canvas.remove();
      return;
    }
    if (canvas.width !== width || canvas.height !== height) {
      Object.assign(canvas, { width, height });
      Object.assign(canvas.style, { width: `${width * CELL}px`, height: `${height * CELL}px` });
    }
    if (canvas.parentElement !== host) host.append(canvas);
    if (!width || !height) return;
    const brush = { cells: new Uint32Array(width * height), width, height };
    sheet(brush);
    colored = brush.cells.findIndex((color) => color >>> 24 > 0);
    const image = new ImageData(new Uint8ClampedArray(brush.cells.buffer), width, height);
    ctx.putImageData(image, 0, 0);
    canvas.dataset.drawn = "";
  };
  new ResizeObserver(() => {
    const [width, height] = size();
    if (width !== canvas.width || height !== canvas.height) draw();
  }).observe(host);
  canvas.addEventListener("contextrestored", draw);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden && colored >= 0 && blank(canvas, colored)) draw();
  });
  return (/** @type {Sheet | null} */ next) => {
    sheet = next;
    draw();
  };
}
