/**
 * The pixel VU meters of the phone, as in v0.7.0 (themes/ritmelli/dj-desk.js): a face canvas with the 120 x 78
 * scale, red 0 dB zone, minor and major ticks and 6-cell digits, and a needle canvas painted only when the window is
 * visible and the angle moves.
 */

/** @typedef {{w: number, h: number, s: number, px: number, py: number, r: number}} Geometry */
/** @typedef {{meter: HTMLElement, face: HTMLCanvasElement, needle: HTMLCanvasElement, geo: Geometry | null, angle: number, painted: number}} Slot */

const INK = "#120A04";
const ZONE = "#8A0202";
const NEEDLE = "#1D120C";
const SWING_DEG = 50;
const MARKS = /** @type {const} */ ([[-40, "-40"], [-20, "-20"], [-10, "-10"], [-5, "-5"], [0, "0"]]);
/** @type {Readonly<Record<string, readonly string[]>>} */
const DIGITS = {
  "-": ["....", "....", "####", "####", "....", "...."],
  "0": [".###.", "##.##", "##.##", "##.##", "##.##", ".###."],
  "1": [".##", "###", ".##", ".##", ".##", ".##"],
  "2": [".###.", "##.##", "...##", "..##.", ".##..", "#####"],
  "4": ["...##", "..###", ".####", "##.##", "#####", "...##"],
  "5": ["#####", "##...", "####.", "...##", "##.##", ".###."],
};

/**
 * @param {Geometry} geo
 * @param {number} angle
 * @param {number} from
 * @param {number} to
 * @param {number} half
 */
function segment(geo, angle, from, to, half) {
  const rad = (angle * Math.PI) / 180;
  const dx = Math.sin(rad), dy = -Math.cos(rad);
  /** @type {[number, number][]} */
  const out = [];
  const xs = [geo.px + dx * from, geo.px + dx * to];
  const ys = [geo.py + dy * from, geo.py + dy * to];
  for (let y = Math.floor(Math.min(...ys) - 1); y <= Math.ceil(Math.max(...ys) + 1); y++) {
    for (let x = Math.floor(Math.min(...xs) - 1); x <= Math.ceil(Math.max(...xs) + 1); x++) {
      const cx = x + 0.5 - geo.px, cy = y + 0.5 - geo.py;
      const along = cx * dx + cy * dy;
      if (along >= from && along <= to && Math.abs(cx * dy - cy * dx) <= half) out.push([x, y]);
    }
  }
  return out;
}

/**
 * @param {Geometry} geo
 * @param {number} fromAngle
 * @param {number} toAngle
 * @param {number} inner
 * @param {number} outer
 */
function arcCells(geo, fromAngle, toAngle, inner, outer) {
  /** @type {[number, number][]} */
  const cells = [];
  for (let y = 0; y < geo.h; y++) {
    for (let x = 0; x < geo.w; x++) {
      const cx = x + 0.5 - geo.px, cy = y + 0.5 - geo.py;
      const dist = Math.hypot(cx, cy), angle = (Math.atan2(cx, -cy) * 180) / Math.PI;
      if (angle >= fromAngle && angle <= toAngle && dist >= inner && dist < outer) cells.push([x, y]);
    }
  }
  return cells;
}

/**
 * @param {CanvasRenderingContext2D} ctx
 * @param {readonly [number, number][]} cells
 * @param {string} color
 */
function fillCells(ctx, cells, color) {
  ctx.fillStyle = color;
  for (const [x, y] of cells) ctx.fillRect(x, y, 1, 1);
}

/**
 * @param {Slot} slot
 * @param {(db: number) => number} angleOfDb
 */
function drawFace(slot, angleOfDb) {
  const w = slot.meter.clientWidth - 8;
  if (w < 20) return;
  const s = w / 120;
  const geo = { w, h: Math.round(78 * s), s, px: 60 * s, py: 96 * s, r: 66 * s };
  slot.face.width = geo.w;
  slot.face.height = geo.h;
  const ctx = /** @type {CanvasRenderingContext2D} */ (slot.face.getContext("2d"));
  fillCells(ctx, arcCells(geo, -SWING_DEG, SWING_DEG, geo.r - 1.5, geo.r + 0.5), INK);
  fillCells(ctx, arcCells(geo, angleOfDb(-3), SWING_DEG, geo.r + 0.5, geo.r + 2.5), ZONE);
  for (let db = -48; db < 0; db += 2) {
    if (!MARKS.some(([mark]) => mark === db)) {
      fillCells(ctx, segment(geo, angleOfDb(db), geo.r - 3.5 * geo.s, geo.r, 0.5), INK);
    }
  }
  const digitHeight = DIGITS["0"].length;
  for (const [db, text] of MARKS) {
    const angle = angleOfDb(db), rad = (angle * Math.PI) / 180;
    const color = db > -4 ? ZONE : INK;
    fillCells(ctx, segment(geo, angle, geo.r - 7 * geo.s, geo.r, 0.9), color);
    const width = [...text].reduce((sum, ch) => sum + DIGITS[ch][0].length + 1, -1);
    let nx = 1, ny = 0;
    for (let radius = geo.r + 5; radius < geo.r + 30; radius += 0.5) {
      nx = Math.min(Math.max(Math.round(geo.px + radius * Math.sin(rad) - width / 2), 1), geo.w - width - 1);
      ny = Math.round(geo.py - radius * Math.cos(rad) - digitHeight / 2);
      const corners = [[nx, ny], [nx + width, ny], [nx, ny + digitHeight], [nx + width, ny + digitHeight]];
      if (corners.every(([cx, cy]) => Math.hypot(cx - geo.px, cy - geo.py) >= geo.r + 2.5)) break;
    }
    ctx.fillStyle = color;
    for (const ch of text) {
      DIGITS[ch].forEach((row, y) => {
        [...row].forEach((bit, x) => {
          if (bit === "#") ctx.fillRect(nx + x, ny + y, 1, 1);
        });
      });
      nx += DIGITS[ch][0].length + 1;
    }
  }
  if (slot.geo?.w !== w) slot.painted = NaN;
  slot.geo = geo;
}

/** @param {Slot} slot */
function drawNeedle(slot) {
  const { geo } = slot;
  if (!geo || slot.painted === slot.angle) return;
  slot.painted = slot.angle;
  if (slot.needle.width !== geo.w || slot.needle.height !== geo.h) {
    slot.needle.width = geo.w;
    slot.needle.height = geo.h;
  }
  const ctx = /** @type {CanvasRenderingContext2D} */ (slot.needle.getContext("2d"));
  ctx.clearRect(0, 0, geo.w, geo.h);
  fillCells(ctx, segment(geo, slot.angle, 0, geo.r + 3 * geo.s, 0.9), NEEDLE);
  slot.needle.dataset.drawn = "";
}

/**
 * Attaches the face and needle canvases of v0.7.0 to the phone meters and returns the updater that paints a needle
 * when its angle moves. Never paints while the tab, the window or the pane of the meters is hidden; repaints on a
 * resize, which the pane gives as it shows again, and invalidates and repaints on tab return, bfcache restore and
 * context restore.
 * @param {HTMLElement} strip
 * @param {(db: number) => number} angleOfDb
 */
export function dressPhoneMeters(strip, angleOfDb) {
  /** @type {Map<string, Slot>} */
  const slots = new Map();
  const visible = () => !document.hidden && strip.checkVisibility({ visibilityProperty: true });
  for (const meter of /** @type {NodeListOf<HTMLElement>} */ (strip.querySelectorAll(".meter"))) {
    const face = Object.assign(document.createElement("canvas"), { className: "vu-face" });
    const needle = Object.assign(document.createElement("canvas"), { className: "vu-needle" });
    face.setAttribute("aria-hidden", "true");
    needle.setAttribute("aria-hidden", "true");
    meter.append(face, needle);
    /** @type {Slot} */
    const slot = { meter, face, needle, geo: null, angle: -SWING_DEG, painted: NaN };
    slots.set(/** @type {string} */ (meter.dataset.level), slot);
    face.addEventListener("contextrestored", () => {
      if (visible()) drawFace(slot, angleOfDb);
      else slot.geo = null;
    });
    needle.addEventListener("contextrestored", () => {
      slot.painted = NaN;
      if (visible()) drawNeedle(slot);
    });
  }
  const paintAll = () => {
    if (!visible()) return;
    for (const slot of slots.values()) {
      const w = slot.meter.clientWidth - 8;
      if (slot.geo?.w !== w) drawFace(slot, angleOfDb);
      drawNeedle(slot);
    }
  };
  const invalidate = () => {
    for (const slot of slots.values()) slot.geo = null;
    paintAll();
  };
  new ResizeObserver(() => paintAll()).observe(strip);
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) invalidate();
  });
  window.addEventListener("pageshow", (event) => {
    if (event.persisted) invalidate();
  });
  /**
   * @param {string} key
   * @param {number} angle
   */
  return (key, angle) => {
    const slot = slots.get(key);
    if (!slot) return;
    slot.angle = angle;
    if (!visible()) return;
    drawNeedle(slot);
  };
}
