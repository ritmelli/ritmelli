/**
 * The felt panel and cables of each half of the effect board on the two-deck desk, as v0.7.0 drew them (desenhaGav of
 * mix.js and cabosMesa of voice-effects.js): a dark brown felt panel with stepped corners, bevel, grain and drop shadow
 * under each row of stompboxes, and black patch cables in 2 px cells with nickel nuts, U-shaped jumpers between
 * neighbours, chrome L-plugs at the ends, wavy runs held by masking tape along the felt, cream ribbed plugs at the
 * sides of the mixer, and the four steel jacks on the mixer edges where those plugs enter.
 * Both canvases live in each .half outside the engine's paint() because the felt shadow and voice-changer clearance
 * extend past the 280 px row and the cables cross out to the desk margin and the mixer.
 */

import { CELL, OUTLINE, boxOf, dot, rgb } from "../engine.js";
import { boxShadow, hash } from "./deck.js";

/** @typedef {[number, number]} Point */
/** @typedef {[number, number, number]} Color */
/** @typedef {{left: number, top: number, right: number, bottom: number, height: number}} Rect */
/** @typedef {{left: number, right: number, bottom: number}} MixerBox */
/** @typedef {{m: Map<number, Color>, x: number, y: number}} Plug */

const DESK_HEIGHT = 1026;
const SHADE = 2;
const FELT_TOP = 8;
const FELT_PAD = 8;
const JACK_ROW = 40;
const HALF_THICK = 1.5;
const EPS = 1e-3;
const FELT_CANVAS = "position: absolute; left: 0; top: 0; z-index: -1; pointer-events: none; image-rendering: pixelated";
const CABLE_CANVAS = "position: absolute; z-index: 0; pointer-events: none; image-rendering: pixelated";

const FELT = {
  outline: OUTLINE,
  light: rgb(88, 78, 68),
  dark: rgb(22, 18, 15),
  light2: rgb(60, 52, 45),
  dark2: rgb(29, 24, 21),
  base: rgb(42, 35, 30),
  warm: rgb(48, 40, 34),
  cool: rgb(37, 31, 26),
  speckDark: rgb(29, 24, 20),
  speckLight: rgb(64, 55, 47),
};

const CABLE_OUTLINE = /** @type {Color} */ ([10, 8, 7]);
const CABLE_SHADOW = /** @type {const} */ ([12, 6, 3, 115]);
const BLACK_WIRE = /** @type {readonly Color[]} */ ([[118, 115, 113], [68, 66, 66], [36, 35, 36], [20, 19, 20]]);
const PLUG_BLACK = /** @type {readonly Color[]} */ ([[116, 113, 111], [24, 23, 24]]);
const NICKEL = /** @type {readonly Color[]} */ ([[236, 236, 232], [166, 166, 164], [100, 100, 98]]);
const TAPE = /** @type {readonly Color[]} */ ([[242, 228, 176], [226, 205, 140], [178, 152, 94]]);
const TAPE_FOLD = /** @type {Color} */ ([206, 182, 118]);
const CHROME = /** @type {readonly Color[]} */ ([[242, 242, 242], [150, 152, 156], [74, 76, 80]]);
const RUBBER = /** @type {readonly Color[]} */ ([[118, 120, 124], [66, 68, 72], [36, 37, 40]]);
const PLUG_CREAM = /** @type {readonly Color[]} */ ([[246, 234, 204], [216, 196, 152], [158, 134, 92]]);
const JACK_OUTLINE = /** @type {Color} */ ([26, 11, 4]);
const JACK_LIGHT = /** @type {Color} */ ([224, 221, 214]);
const JACK_MID = /** @type {Color} */ ([154, 145, 137]);
const JACK_DARK = /** @type {Color} */ ([96, 90, 84]);

/** @param {number} v */
const even = (v) => Math.round(v / CELL + EPS) * CELL;

/**
 * @param {number} i
 * @param {number} k
 */
function cableRand(i, k) {
  const v = Math.sin(i * 127.1 + k * 311.7) * 43758.5453;
  return v - Math.floor(v);
}

/**
 * Uniform cubic B-spline with tripled endpoints, sampled at roughly one point per cell.
 * @param {Point[]} points
 * @returns {Point[]}
 */
function bspline(points) {
  const q = [points[0], points[0], ...points, points[points.length - 1], points[points.length - 1]];
  /** @type {Point[]} */
  const out = [];
  for (let i = 0; i + 3 < q.length; i++) {
    const [a, b, c, d] = q.slice(i, i + 4);
    const n = Math.max(3, Math.ceil(Math.hypot(c[0] - b[0], c[1] - b[1])));
    for (let s = i ? 1 : 0; s <= n; s++) {
      const u = s / n, u2 = u * u, u3 = u2 * u;
      const w0 = (1 - u) ** 3 / 6;
      const w1 = (3 * u3 - 6 * u2 + 4) / 6;
      const w2 = (-3 * u3 + 3 * u2 + 3 * u + 1) / 6;
      const w3 = u3 / 6;
      out.push([w0 * a[0] + w1 * b[0] + w2 * c[0] + w3 * d[0], w0 * a[1] + w1 * b[1] + w2 * c[1] + w3 * d[1]]);
    }
  }
  return out;
}

/**
 * Pixel buffer for cables and plugs in 2 px cells, with 1-cell outlines and 1-cell hard drop shadow.
 * @param {number} W
 * @param {number} H
 */
function cableGrid(W, H) {
  const px = new Uint8ClampedArray(W * H * 4);
  const owner = new Int16Array(W * H).fill(-1);
  let ids = 0;
  /**
   * @param {number} x
   * @param {number} y
   */
  const cell = (x, y) => (x >= 0 && y >= 0 && x < W && y < H ? y * W + x : -1);
  /**
   * @param {number} i
   * @param {Color} c
   * @param {number} id
   */
  const put = (i, c, id) => {
    px[i * 4] = c[0];
    px[i * 4 + 1] = c[1];
    px[i * 4 + 2] = c[2];
    px[i * 4 + 3] = 255;
    owner[i] = id;
  };
  return {
    cell,
    /**
     * Steel jack socket on the left or right edge of the mixer panel.
     * @param {number} xa
     * @param {number} cyJ
     */
    jack(xa, cyJ) {
      for (let yy = cyJ - 4; yy <= cyJ + 4; yy++) {
        for (let x = xa; x <= xa + 4; x++) {
          const i = cell(x, yy);
          if (i < 0) continue;
          const border = x === xa || x === xa + 4 || yy === cyJ - 4 || yy === cyJ + 4;
          put(i, border ? JACK_OUTLINE : yy === cyJ - 3 ? JACK_LIGHT : yy === cyJ + 3 ? JACK_DARK : JACK_MID, -2);
        }
      }
      for (let x = xa + 1; x <= xa + 3; x++) {
        const i = cell(x, cyJ + 5);
        if (i >= 0) put(i, JACK_MID, -2);
      }
    },
    /**
     * @param {Point[]} pts
     * @param {readonly Color[]} [palette]
     * @returns {Map<number, Color>}
     */
    wire(pts, palette = BLACK_WIRE) {
      /** @type {Map<number, number>} */
      const d = new Map();
      for (let i = 0; i < pts.length - 1; i++) {
        const [ax, ay] = pts[i], [bx, by] = pts[i + 1], dx = bx - ax, dy = by - ay;
        const l2 = dx * dx + dy * dy, l = Math.sqrt(l2);
        let nx = -dy / l, ny = dx / l;
        if (nx + ny > 0) [nx, ny] = [-nx, -ny];
        for (let y = Math.floor(Math.min(ay, by) - 4); y <= Math.ceil(Math.max(ay, by) + 4); y++) {
          for (let x = Math.floor(Math.min(ax, bx) - 4); x <= Math.ceil(Math.max(ax, bx) + 4); x++) {
            const c = cell(x, y);
            if (c < 0) continue;
            const ox = x + 0.5 - ax, oy = y + 0.5 - ay;
            const t = Math.max(0, Math.min(1, (ox * dx + oy * dy) / l2));
            const ex = ox - t * dx, ey = oy - t * dy, s = Math.hypot(ex, ey), o = d.get(c);
            if (s <= HALF_THICK && (o === undefined || s < Math.abs(o))) d.set(c, ex * nx + ey * ny >= 0 ? s : -s);
          }
        }
      }
      /** @type {Map<number, Color>} */
      const m = new Map();
      const k = 3 / HALF_THICK;
      for (const [c, s] of d) {
        m.set(c, s * k >= 2 ? palette[0] : s * k >= 1 ? palette[1] : s * k >= -1 ? palette[2] : palette[3]);
      }
      return m;
    },
    /**
     * @param {Map<number, Color>} m
     * @param {number[]} [joined]
     * @param {Set<number>} [gaps]
     */
    piece(m, joined = [], gaps) {
      const id = ids++;
      for (const i of m.keys()) {
        const x = i % W;
        for (const v of [x > 0 ? i - 1 : -1, x < W - 1 ? i + 1 : -1, i - W, i + W]) {
          if (v >= 0 && v < W * H && !m.has(v) && owner[v] !== -2 && !joined.includes(owner[v]) && !gaps?.has(v)) {
            put(v, CABLE_OUTLINE, id);
          }
        }
      }
      for (const [i, c] of m) put(i, c, id);
      if (gaps) for (const v of gaps) owner[v] = -3;
      return id;
    },
    shadow() {
      for (let i = 0; i < W * H; i++) {
        const k = i + W + 1;
        if (owner[i] >= 0 && i % W < W - 1 && k < W * H && owner[k] === -1) px.set(CABLE_SHADOW, k * 4);
      }
    },
    /** @param {HTMLCanvasElement} canvas */
    commit(canvas) {
      canvas.width = W;
      canvas.height = H;
      /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d")).putImageData(new ImageData(px, W, H), 0, 0);
    },
  };
}

/** @typedef {ReturnType<typeof cableGrid>} Grid */

/**
 * Cream ribbed plug with nickel nut: pointing down from the bottom of an element (dir = 1), or sideways at the left
 * (dir = -2) or right (dir = 2) side of the mixer.
 * @param {Grid} T
 * @param {number} col
 * @param {number} row
 * @param {1 | -2 | 2} dir
 * @returns {Plug}
 */
function mixerPlug(T, col, row, dir) {
  /** @type {Map<number, Color>} */
  const m = new Map();
  const [light, mid, dark] = PLUG_CREAM;
  if (dir === 1) {
    for (let y = row; y < row + 2; y++) {
      for (let x = col - 3; x < col + 4; x++) {
        const k = T.cell(x, y);
        if (k >= 0) m.set(k, y === row || x === col - 3 ? NICKEL[0] : NICKEL[2]);
      }
    }
    for (let j = 0; j < 5; j++) {
      for (let i = -2; i <= 2; i++) {
        const k = T.cell(col + i, row + 2 + j);
        if (k >= 0) m.set(k, i === -2 ? light : i === 2 ? dark : j % 2 ? dark : i === -1 ? light : mid);
      }
    }
    return { m, x: col + 0.5, y: row + 6.5 };
  }
  const nx = dir > 0 ? col : col - 1, cx0 = dir > 0 ? col + 2 : col - 6;
  for (let y = row - 3; y < row + 4; y++) {
    for (let x = nx; x < nx + 2; x++) {
      const k = T.cell(x, y);
      if (k >= 0) m.set(k, y === row - 3 || x === nx ? NICKEL[0] : NICKEL[2]);
    }
  }
  for (let i = 0; i < 5; i++) {
    for (let j = -2; j <= 2; j++) {
      const k = T.cell(cx0 + i, row + j);
      if (k >= 0) m.set(k, j === -2 ? light : j === 2 ? dark : i % 2 ? dark : j === -1 ? light : mid);
    }
  }
  return { m, x: dir > 0 ? cx0 + 4.5 : cx0, y: row + 0.5 };
}

/**
 * Nickel nut (2 x 8 cells) and dark metal pin (1 x 4 cells) at a pedal's side jack.
 * @param {(x: number, y: number, c: Color) => void} put
 * @param {number} x
 * @param {number} y
 * @param {number} pinX
 */
function pedalNut(put, x, y, pinX) {
  for (let j = 0; j < 8; j++) {
    put(x, y + j, j < 6 ? NICKEL[0] : NICKEL[1]);
    put(x + 1, y + j, j === 0 ? NICKEL[0] : j < 6 ? NICKEL[1] : NICKEL[2]);
  }
  for (let j = 2; j < 6; j++) put(pinX, y + j, j === 2 ? NICKEL[1] : NICKEL[2]);
}

/**
 * Short U-shaped patch cable between two neighbouring pedals (4-cell gap).
 * @param {Grid} T
 * @param {number} xe
 * @param {number} xd
 * @param {number} y
 * @param {number} leg
 */
function uJumper(T, xe, xd, y, leg) {
  /** @type {Map<number, Color>} */
  const m = new Map();
  const [light, dark] = PLUG_BLACK;
  const [cb, cm, ck, cs] = BLACK_WIRE;
  /**
   * @param {number} x
   * @param {number} yy
   * @param {Color} c
   */
  const put = (x, yy, c) => {
    const i = T.cell(x, yy);
    if (i >= 0) m.set(i, c);
  };
  const b = xe - 1, right = xd + 1;
  pedalNut(put, xe - 2, y - 1, xe);
  pedalNut(put, xd + 1, y - 1, xd);
  for (const a of [xe + 1, xd - 2]) {
    for (let j = 0; j < 6; j++) {
      put(a, y + j, j === 5 ? dark : light);
      put(a + 1, y + j, j === 0 ? light : dark);
    }
  }
  const legs = [b, xd - 1], slit = xd - 2, y0 = y + 9, y1 = y0 + leg;
  for (const p of legs) {
    for (let k = 0; k < 3; k++) {
      put(p + k, y + 7, k ? RUBBER[1] : RUBBER[0]);
      put(p + k, y + 8, RUBBER[2]);
    }
    for (let j = y0; j < y1; j++) {
      put(p, j, cb);
      put(p + 1, j, cm);
      put(p + 2, j, ck);
    }
  }
  /** @type {Set<number>} */
  const gaps = new Set();
  for (let j = y + 8; j < y1 - 1; j++) {
    const k = T.cell(slit, j);
    if (k >= 0) gaps.add(k);
  }
  for (let x = b; x <= right; x++) {
    put(x, y1, x === b ? cb : x === b + 1 ? cm : x === right ? ck : x >= xe + 2 && x <= xd - 1 ? cb : cm);
  }
  for (let x = xe; x <= xd; x++) put(x, y1 + 1, x === xd ? ck : cm);
  for (let x = xe + 1; x <= xd - 1; x++) put(x, y1 + 2, x === xd - 1 ? cs : ck);
  return { m, gaps };
}

/**
 * Chrome L-plug at the outer or inner end of a pedal row (side = 1 right, -1 left; way = 1 down, -1 up).
 * @param {Grid} T
 * @param {number} edge
 * @param {number} y
 * @param {-1 | 1} side
 * @param {-1 | 1} way
 * @returns {Plug}
 */
function pedalLPlug(T, edge, y, side, way) {
  /** @type {Map<number, Color>} */
  const m = new Map();
  const midLight = /** @type {Color} */ (CHROME[0].map((v, k) => Math.round((v + CHROME[1][k]) / 2)));
  /**
   * @param {number} x
   * @param {number} yy
   * @param {Color} c
   */
  const put = (x, yy, c) => {
    const i = T.cell(x, yy);
    if (i >= 0) m.set(i, c);
  };
  /** @param {number} k */
  const c = (k) => edge + side * k;
  /** @param {number} j */
  const row = (j) => (way > 0 ? y + j : y + 5 - j);
  /**
   * @param {number} k0
   * @param {number} k1
   */
  const span = (k0, k1) => [Math.min(c(k0), c(k1)), Math.max(c(k0), c(k1))];
  pedalNut(put, Math.min(c(0), c(1)), y - 1, c(2));
  /** @type {Set<string>} */
  const chrome = new Set();
  /**
   * @param {number} x
   * @param {number} j
   */
  const key = (x, j) => `${x},${j}`;
  const cut = new Set([key(10, 0), key(9, 0), key(10, 1)]);
  for (let j = 0; j < 15; j++) {
    for (let k = 3; k <= 10; k++) {
      if ((k >= 5 || j < 6) && !cut.has(key(k, j))) chrome.add(key(c(k), row(j)));
    }
  }
  const [b0, b1] = span(5, 10);
  for (const s of chrome) {
    const [x, j] = s.split(",").map(Number);
    /**
     * @param {number} dx
     * @param {number} dj
     */
    const has = (dx, dj) => chrome.has(key(x + dx, j + dj));
    const body = x >= b0 && x <= b1;
    put(
      x,
      j,
      !has(0, -1) || !has(-1, 0) ? CHROME[0]
        : !has(1, 0) || !has(0, 1) ? CHROME[2]
          : body && x === b0 + 1 ? CHROME[0] : body && x === b0 + 2 ? midLight : CHROME[1],
    );
  }
  const [f0, f1] = span(6, 9);
  for (let j = 15; j < 22; j++) {
    for (let x = f0; x <= f1; x++) put(x, row(j), j % 2 ? RUBBER[2] : x === f0 ? RUBBER[0] : RUBBER[1]);
  }
  return { m, x: (f0 + f1 + 1) / 2, y: way > 0 ? y + 22 : y - 16 };
}

/**
 * Masking tape strip crossed over a cable, holding it onto the felt.
 * @param {Grid} T
 * @param {number} x
 * @param {number} y
 * @param {number} seed
 * @param {number} length
 * @param {number} width
 * @param {number} tilt
 */
function crossTape(T, x, y, seed, length, width, tilt) {
  /** @type {Map<number, Color>} */
  const m = new Map();
  const [light, mid, dark] = TAPE;
  /**
   * @param {number} j
   * @param {number} c
   */
  const torn = (j, c) => (j === 0 || j === length - 1) && (c === 0 || c === width - 1 || cableRand(seed, c * 5 + j) < 0.3);
  for (let j = 0; j < length; j++) {
    for (let c = 0; c < width; c++) {
      if (torn(j, c)) continue;
      const k = T.cell(Math.round(x - width / 2 + c + (j - (length - 1) / 2) * tilt), Math.round(y - length / 2 + j));
      if (k < 0) continue;
      const d = j + 0.5 - length / 2, over = Math.abs(d) < 1.6, drop = d >= 1.6 && d < 2.6;
      const head = j === 0 || (j === 1 && torn(0, c));
      const foot = j === length - 1 || (j === length - 2 && torn(length - 1, c));
      m.set(k, head ? light : foot ? dark : c === width - 1 ? (over ? mid : TAPE_FOLD) : over || c === 0 ? light : drop ? TAPE_FOLD : mid);
    }
  }
  return m;
}

/**
 * Painted body rectangle of a stompbox button in unscaled desk px (matching v0.7.0's borderless pedal box).
 * @param {HTMLButtonElement} button
 * @returns {Rect}
 */
function pedalRect(button) {
  const box = boxOf(button);
  const left = box.left + button.clientLeft;
  const top = box.top + button.clientTop;
  const width = (Math.floor(button.clientWidth / CELL) - 1) * CELL;
  const height = Math.floor(button.clientHeight / CELL) * CELL;
  return { left, top, right: left + width, bottom: top + height, height };
}

/**
 * Stompbox buttons of a half in left-to-right order (excluding the voice selector buttons inside .pedal).
 * @param {HTMLElement} half
 * @returns {HTMLButtonElement[]}
 */
function pedalsOf(half) {
  return [.../** @type {NodeListOf<HTMLButtonElement>} */ (half.querySelectorAll(".group > button, .group > .pedal > button[value]"))];
}

/**
 * Bottom edge of the felt panel in unscaled desk px, shared by both halves (fundoDoFeltro of v0.7.0).
 * @param {HTMLElement} effects
 */
function feltBottom(effects) {
  const buttons = /** @type {NodeListOf<HTMLButtonElement>} */ (effects.querySelectorAll(".group > button, .group > .pedal > button[value]"));
  let tallest = 0;
  let top = 0;
  for (const button of buttons) {
    const rect = pedalRect(button);
    if (!top) top = rect.top;
    tallest = Math.max(tallest, rect.height);
  }
  const margin = effects.querySelector(".group > .pedal > button[value]") ? 16 : 20;
  return top + tallest + margin;
}

/**
 * Paints the dark brown felt panel with its bevel, grain and drop shadow under one half of the effect board.
 * @param {HTMLCanvasElement} canvas
 * @param {DOMRect} halfBox
 * @param {Rect[]} rects
 * @param {number} bottomPx
 */
function drawFelt(canvas, halfBox, rects, bottomPx) {
  const W = Math.round(halfBox.width / CELL);
  const x0 = Math.round((rects[0].left - FELT_PAD - halfBox.left) / CELL);
  const x1 = Math.round((rects[rects.length - 1].right + FELT_PAD - halfBox.left) / CELL);
  const y0 = FELT_TOP, y1 = Math.round((bottomPx - halfBox.top) / CELL);
  const w = x1 - x0, h = y1 - y0, width = W + SHADE, height = y1 + SHADE;
  const brush = { cells: new Uint32Array(width * height), width, height };
  boxShadow(brush, x0, y0, x1, y1, SHADE, SHADE, 3);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const ex = Math.min(x, w - 1 - x), ey = Math.min(y, h - 1 - y), d = Math.min(ex, ey), s = ex + ey;
      if (s < 3) continue;
      const topLeft = ey <= ex ? y < h / 2 : x < w / 2;
      let color;
      if (s === 3 || d === 0) color = FELT.outline;
      else if (d === 1 || s === 4) color = topLeft ? FELT.light : FELT.dark;
      else if (d === 2 || s === 5) color = topLeft ? FELT.dark2 : FELT.light2;
      else {
        const hh = hash(x, y, 61);
        const m = hash(x >> 3, y >> 3, 17) + 0.5 * hash(x >> 2, (y + 1) >> 2, 29);
        color = hh < 0.06 ? FELT.speckDark : hh > 0.96 ? FELT.speckLight : m > 1.05 ? FELT.warm : m < 0.4 ? FELT.cool : FELT.base;
      }
      dot(brush, x0 + x, y0 + y, color);
    }
  }
  canvas.width = width;
  canvas.height = height;
  Object.assign(canvas.style, { width: `${CELL * width}px`, height: `${CELL * height}px` });
  const image = new ImageData(new Uint8ClampedArray(brush.cells.buffer), width, height);
  /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d")).putImageData(image, 0, 0);
}

/**
 * Painted panel rectangle of a pixel-art host in unscaled desk px, excluding its SHADE-cell drop shadow.
 * @param {HTMLElement} element
 */
function paintedBox(element) {
  const box = boxOf(element);
  const width = (Math.floor(element.clientWidth / CELL) - SHADE) * CELL;
  const height = (Math.floor(element.clientHeight / CELL) - SHADE) * CELL;
  return { left: box.left, right: box.left + width, bottom: box.top + height, width };
}

/**
 * Right-side mixer jack Y coordinates in unscaled desk px (jacksMesa of v0.7.0): red and white RCA from quick sounds
 * (`v`, `b`), and the right effect board pair (`p`, `p2`).
 * @param {{bottom: number}} M
 * @param {{bottom: number}} P
 */
function rightJacks(M, P) {
  const end = even(M.bottom - 24);
  const v = Math.min(even(P.bottom + 22), end - 60);
  return { v, b: v + 18, p: v + 40, p2: v + 60 };
}

/**
 * Mixer jack Y coordinates in unscaled desk px (jacksMesa of v0.7.0).
 * @param {DOMRect} G
 * @param {MixerBox} M
 * @param {{right: number, bottom: number}} P
 */
function mixerJacks(G, M, P) {
  return { a: even(G.top + 26), a2: even(M.bottom - 30), ...rightJacks(M, P) };
}

/**
 * Paints the U jumpers, end L-plugs, wavy felt cables, masking tape, mixer plugs and steel jacks of one half.
 * @param {HTMLCanvasElement} canvas
 * @param {boolean} left
 * @param {DOMRect} G
 * @param {Rect[]} R
 * @param {MixerBox} M
 * @param {{right: number, bottom: number}} P
 * @param {number} F
 */
function drawCables(canvas, left, G, R, M, P, F) {
  const J = mixerJacks(G, M, P);
  const B = { left: R[0].left - FELT_PAD, right: R[R.length - 1].right + FELT_PAD };
  const x0 = even(left ? G.left - 20 : M.right - 10);
  const x1 = even(left ? M.left + 10 : G.right + 20);
  const y0 = even(G.top - 12);
  const W = (x1 - x0) / CELL, H = Math.ceil((DESK_HEIGHT - y0) / CELL);
  const T = cableGrid(W, H);
  /** @param {number} v */
  const cx = (v) => Math.floor((v - x0) / CELL + EPS);
  /** @param {number} v */
  const cy = (v) => Math.floor((v - y0) / CELL + EPS);
  const n = R.length, yj = cy(R[0].top) + JACK_ROW;
  /**
   * @param {Point[]} ctrl
   * @param {...Plug} plugs
   */
  const connect = (ctrl, ...plugs) => {
    const pts = bspline(ctrl), wireId = T.piece(T.wire(pts));
    for (const p of plugs) T.piece(p.m, [wireId]);
    return pts;
  };
  const xp0 = cx(R[0].left), xp1 = cx(R[n - 1].right);
  /** @param {number} x */
  const foot = (x) => Math.max(cy(R[0].bottom), ...R.filter((r) => x >= cx(r.left) - 3 && x <= cx(r.right) + 3).map((r) => cy(r.bottom)));
  /** @param {number} x */
  const narrow = (x) => cy(F) - foot(x) <= 10;
  /** @param {number} x */
  const ceil = (x) => foot(x) + (narrow(x) ? 3 : 3.5);
  /** @param {number} x */
  const floor = (x) => cy(F) + (narrow(x) ? 1 : -5.5);
  /** @param {number} x */
  const mid = (x) => (ceil(x) + floor(x)) / 2;

  /**
   * @param {number} xa
   * @param {number} xb
   * @param {number} seed
   * @param {boolean} high
   * @returns {Point[]}
   */
  const waves = (xa, xb, seed, high) => {
    const s = Math.sign(xb - xa);
    /** @type {Point[]} */
    const pts = [];
    const base = Math.min(...R.map((r) => cy(r.bottom)));
    const deep = R.filter((r) => cy(r.bottom) > base)
      .map((r) => /** @type {[number, number, number]} */ ([cx(r.left) - 7, cx(r.right) + 7, (cy(r.bottom) + cy(F)) / 2 + 0.5]))
      .filter(([l, r]) => l > Math.min(xa, xb) && r < Math.max(xa, xb));
    for (let j = 0, x = xa; ; j++, high = !high) {
      x += s * (20 + cableRand(seed, j) * 18);
      if ((xb - x) * s < 14) break;
      if (deep.some(([l, r]) => x > l - 6 && x < r + 6)) continue;
      const y = high ? ceil(x) + cableRand(seed, j + 20) * 2 : floor(x) - cableRand(seed, j + 40) * 2.5;
      pts.push([x - 3, y], [x + 3, y]);
    }
    for (const [l, r, y] of deep) pts.push([l, y], [l + 9, y], [r - 9, y], [r, y]);
    return pts.sort((p, q) => p[0] - q[0]);
  };

  /**
   * @param {Point[]} pts
   * @param {number} x
   * @param {number} seed
   */
  const tape = (pts, x, seed) => {
    let q = -1, best = Infinity;
    for (let j = 2; j + 2 < pts.length; j++) {
      const [px, py] = pts[j];
      if (Math.abs(px - x) > 30 || px < xp0 + 6 || px > xp1 - 6) continue;
      const slope = (pts[j + 2][1] - pts[j - 2][1]) / (pts[j + 2][0] - pts[j - 2][0]);
      const d = Math.abs(py - (foot(px) + cy(F)) / 2) + 4 * Math.abs(slope);
      if (d < best) {
        best = d;
        q = j;
      }
    }
    const slope = (pts[q + 2][1] - pts[q - 2][1]) / (pts[q + 2][0] - pts[q - 2][0]);
    const len = Math.min(11, cy(F) - foot(pts[q][0]) - 2);
    T.piece(crossTape(T, pts[q][0], pts[q][1], seed, len, 6, -slope + (cableRand(seed, 7) < 0.5 ? -0.2 : 0.2)));
  };

  /**
   * @param {number} x
   * @param {number} y
   * @param {-1 | 1} f
   * @param {number} r
   * @param {number} ry
   * @returns {Point[]}
   */
  const loopOut = (x, y, f, r, ry) => [
    [x, y], [x, y + 3], [(x + r + 7 * f) / 2, y + 7], [r + 7 * f, ry + 24],
    [r + 7 * f, ry + 42], [r + 5 * f, ry + 54], [r + f, ceil(r - 3 * f) + 1.5], [r - 9 * f, mid(r - 9 * f)],
  ];

  for (let k = 0; k + 1 < n; k++) {
    const leg = 8 + Math.round(cableRand(k + (left ? 0 : 9), 5) * 3);
    const { m, gaps } = uJumper(T, cx(R[k].right) - 1, cx(R[k + 1].left), yj, leg);
    T.piece(m, [], gaps);
  }

  const tapeX = cx((R[(n >> 1) - 1].right + R[n >> 1].left) / 2);
  if (left) {
    T.jack(cx(M.left), cy(J.a));
    T.jack(cx(M.left), cy(J.a2));
    const entry = pedalLPlug(T, cx(R[n - 1].right) - 1, yj, 1, -1);
    const m = mixerPlug(T, cx(M.left) - 1, cy(J.a), -2);
    const h = entry.y - m.y;
    connect(
      [[entry.x, entry.y], [entry.x, entry.y - 4], [entry.x - 2, entry.y - h * 0.35], [entry.x - 3, m.y + h * 0.3],
        [entry.x - 1, m.y + 2], [m.x - 2, m.y], [m.x, m.y]],
      entry,
      m,
    );
    const exit = pedalLPlug(T, cx(R[0].left), yj, -1, 1);
    const v = mixerPlug(T, cx(M.left) - 1, cy(J.a2), -2);
    const xin = cx(B.right), rx = cx(R[0].left) - 3.5;
    const start = loopOut(exit.x, exit.y, -1, rx, yj + 12);
    const o = waves(rx + 12, xin - 6, 3, true);
    const pts = connect(
      [...start, ...o, [xin - 4, mid(xin - 4)], [xin + 1, mid(xin - 4) - 1], [v.x - 4, v.y + 3], [v.x - 1, v.y], [v.x, v.y]],
      exit,
      v,
    );
    tape(pts, tapeX, 5);
  } else {
    T.jack(cx(M.right) - 5, cy(J.p));
    T.jack(cx(M.right) - 5, cy(J.p2));
    const exit = pedalLPlug(T, cx(R[0].left), yj, -1, 1);
    const m = mixerPlug(T, cx(M.right), cy(J.p), 2);
    const xv = cx((P.right + G.left) / 2), yp = cy(P.bottom) + 8, yc = cy(J.p) + 8;
    connect(
      [[exit.x, exit.y], [exit.x, exit.y + 2], [exit.x - 4, yj + 26], [xv, yj + 28], [xv, yp], [xv - 2, yc - 4],
        [xv - 14, yc], [m.x + 28, yc + 1], [m.x + 8, m.y + 3], [m.x, m.y]],
      exit,
      m,
    );
    const m2 = mixerPlug(T, cx(M.right), cy(J.p2), 2);
    const entry = pedalLPlug(T, cx(R[n - 1].right) - 1, yj, 1, 1);
    const xin = cx(B.left), xm = cx((M.right + G.left) / 2);
    const ground = cy(Math.min(M.bottom + 10, F - 2));
    /** @type {Point[]} */
    const start = [
      [m2.x, m2.y], [m2.x + 6, m2.y + 2], [m2.x + 12, m2.y + 9], [xm - 30, ground - 1], [xm, ground],
      [xm + 34, ground - 3], [xin - 12, mid(xin + 8) + 2], [xin - 2, mid(xin + 8) + 1], [xin + 8, mid(xin + 8)],
    ];
    const xa = cx((R[n - 1].left + R[n - 1].right) / 2);
    /** @type {Point[]} */
    const o = [...waves(xa - 6, xin + 12, 4, false), [xa - 3, ceil(xa) + 1], [xa + 3, ceil(xa) + 1]];
    const pts = connect(
      [...start, ...o, ...loopOut(entry.x, entry.y, 1, cx(R[n - 1].right) - 1 + 4.5, yj + 12).reverse()],
      m2,
      entry,
    );
    tape(pts, tapeX, 6);
  }
  T.shadow();
  Object.assign(canvas.style, { left: `${x0 - G.left}px`, top: `${y0 - G.top}px`, width: `${W * CELL}px`, height: `${H * CELL}px` });
  T.commit(canvas);
}

/**
 * Attaches the felt and cable layers to both halves of the effect board on the two-deck desk.
 * @param {HTMLElement} desk
 * @param {HTMLElement} effects
 * @param {HTMLElement} mix
 * @param {HTMLElement} shelf
 */
export function board(desk, effects, mix, shelf) {
  const halves = [.../** @type {NodeListOf<HTMLElement>} */ (effects.querySelectorAll(":scope > .half"))];
  const quick = /** @type {HTMLElement} */ (shelf.querySelector(".quick"));
  const layers = halves.map((half, index) => {
    const felt = document.createElement("canvas");
    felt.setAttribute("aria-hidden", "true");
    felt.style.cssText = FELT_CANVAS;
    const cables = document.createElement("canvas");
    cables.setAttribute("aria-hidden", "true");
    cables.style.cssText = CABLE_CANVAS;
    return { half, left: index === 0, felt, cables };
  });

  const draw = () => {
    if (document.hidden || !getComputedStyle(desk).getPropertyValue("--desk-width")) return;
    const M = paintedBox(mix);
    const rightHalfBox = boxOf(halves[1]);
    const leftHalfBox = boxOf(halves[0]);
    const P = quick.offsetWidth ? paintedBox(quick) : { right: rightHalfBox.left - 12, bottom: leftHalfBox.top };

    for (const { half, left, felt, cables } of layers) {
      const buttons = pedalsOf(half);
      if (!buttons.length) continue;
      if (felt.parentElement !== half) half.prepend(felt);
      if (cables.parentElement !== half) half.append(cables);
      const halfBox = left ? leftHalfBox : rightHalfBox;
      const rects = buttons.map(pedalRect);
      const bottomPx = feltBottom(effects);
      drawFelt(felt, halfBox, rects, bottomPx);
      drawCables(cables, left, halfBox, rects, M, P, bottomPx);
    }
  };

  for (const { half, felt, cables } of layers) {
    new MutationObserver((changes) => {
      const own = (/** @type {Node} */ node) => node === felt || node === cables;
      if (changes.some(({ addedNodes, removedNodes }) => [...addedNodes, ...removedNodes].some((node) => !own(node)))) draw();
    }).observe(half, { childList: true });
    felt.addEventListener("contextrestored", draw);
    cables.addEventListener("contextrestored", draw);
  }
  const sized = new ResizeObserver(draw);
  sized.observe(desk);
  sized.observe(mix);
  sized.observe(quick);
  document.addEventListener("visibilitychange", draw);
}
