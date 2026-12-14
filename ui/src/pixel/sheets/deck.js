/**
 * The turntable of the desk in pixel art, over the deck piece or the next deck piece, as v0.7.0 drew it.
 *
 * The case of wood around the cream plate, with two screws and the round knob of the corner; where the side of the deck
 * shows, the plaque with its letter in place of the upper screw and the nameplate RITMELLI 33 / 45 RPM under the keys,
 * and where the parts lie beside the lid, a thinner case, as the DJ desk of v0.7.0 drew them; no layout shows the side
 * or lays the parts beside the lid now. Elsewhere, on the phone and on the desk, the nameplate is printed at the right
 * of the plate, under the canvas, which leaves its cells clear, in letters sized to the turntable as v0.7.0 sized them;
 * on the phone it sits at the bottom right corner of the plate, in place of the lower screw, and on the desk at the
 * foot of the lid. On the lid: the platter with its strobe marks, the record with its grooves and its label, or the
 * bare mat with no record, with the word ritmelli faded on it but where the side shows, the spindle, the base of the
 * pivot, the rest and the arm. Under the lid, or on its right where the parts lie beside it, as the DJ desk of v0.7.0
 * did: the label of the state with its lamp on the screen of the title, the title, its channel and its tempo on the
 * glass, the times, the bar and the keys. The texts are in a 5x7 bitmap face, bold but for the channel and the tempo,
 * and a letter the face lacks is read from VT323 on its grid. On the glass, an empty deck shows the short form of its
 * title and of its hint, and the save of the deck on air sits at the end of the channel line, as v0.7.0 did.
 * The label of the record is plain wine, or the cover of the track once its picture loads. The cover sits on a canvas
 * of its own under the canvas of the engine, which leaves the label clear: a cover that does not let its pixels be
 * read can still be drawn there, and the turn paints that canvas alone. It turns once in 1.8 s while the deck plays or
 * loads, and stands when the deck does neither and with reduced motion; it is not painted while the page is hidden.
 * On the phone, a track with no picture, or whose picture fails, has the first letter of its title on the color of its
 * cover in place of the picture, as v0.7.0 did.
 * The real elements of the piece stay over the canvas, with the click, the focus, the state and the text: the
 * piece.css makes them transparent once the canvas has data-drawn, and leaves room for the lid. The sheet reads their
 * place and their text, the record, its cover and the state from what shown() gives, and where the arm sits from
 * tonearm.js of the deck piece.
 * dress(root, shown) draws it on the desk, and again when the piece changes or when the function it returns runs. On
 * the phone it draws the turntable alone, in its case, on a lid of its own above the title, as the stage of v0.7.0
 * drew it, and only while the lid is in view and the page shows: a lid that changes size out of sight stays blank
 * until it comes into sight. There the record comes in and leaves, and the arm slides, as on the stage of v0.7.0.
 * shown() gives the track and the status the turntable shows: the playback of the mirror on the deck piece.
 */

import { coverColors } from "../../pieces/cover.js";
import { needle } from "../../pieces/deck/tonearm.js";
import { t } from "../../texts.js";
import { CELL, CREAM, INK, OUTLINE, OUTLINE_SOFT, PLATE, SHADOW, SHADOW_SOFT, WOOD, boxOf, dot, paint, rgb } from "../engine.js";
import { advance, write as engrave } from "../letters.js";

/** @import { Shown } from "../../pieces/deck/tonearm.js" */
/** @import { Brush } from "../engine.js" */
/** @import { Face } from "../letters.js" */
/** @typedef {{advance: number, width: number, height: number, dx: number, dy: number, bits: Uint8Array}} Glyph */
/** @typedef {{x0: number, y0: number, x1: number, y1: number}} Box */
/** @typedef {(dx: number, dy: number, r: number) => number} Shade */
/**
 * @typedef {{cx: number, cy: number, Rp: number, Rr: number, Rf: number, Rl: number, Ri: number, record: boolean,
 *   Px: number, Py: number, L: number, Rb: number, Dy: number}} Turntable
 */
/**
 * @typedef {{status: HTMLElement, title: HTMLElement, channel: HTMLElement, tempo: HTMLElement, times: HTMLElement[],
 *   bar: HTMLInputElement, keys: HTMLButtonElement[]}} Parts
 */
/** @typedef {{src: string, image: HTMLImageElement | null, readable: boolean}} Cover */
/**
 * @typedef {{image: HTMLImageElement, radius: number, size: number, big: HTMLCanvasElement, plain: HTMLCanvasElement,
 *   palette: number[][] | null, frames: ImageData[]}} Label
 */

const AMBER = [rgb(255, 214, 110), rgb(240, 170, 54), rgb(178, 106, 28)];
const AMBER_RIM = [AMBER[2], rgb(255, 238, 178), AMBER[0], rgb(250, 194, 84), AMBER[1], rgb(214, 140, 42)];
const BRASS_RIM = [rgb(120, 96, 58), rgb(232, 216, 182), rgb(218, 196, 150), rgb(200, 176, 128), rgb(172, 146, 98), rgb(150, 124, 80)];
const GLASS = rgb(22, 17, 14);
const TEMPO_TONES = [rgb(176, 154, 124), rgb(243, 167, 60), rgb(127, 227, 245)];
const TEMPO_DOWN = 21;
const TEMPO_GAP = 3;
const CHANNEL_TONE = rgb(176, 160, 138);
const CHANNEL_DOWN = 10;
const GLASS_LINES = 28;
const ELLIPSIS = "...";
const SAVE_SIZE = 9;
const SAVE_GAP = 3;
const SAVE_RING = [
  "...###...", ".##...##.", ".#.....#.", "#.......#", "#.......#", "#.......#", ".#.....#.", ".##...##.", "...###...",
];
const SAVE_PLUS = [[4, 2], [4, 3], [2, 4], [3, 4], [4, 4], [5, 4], [6, 4], [4, 5], [4, 6]];
const SAVE_CHECK = [[2, 4], [3, 5], [4, 6], [5, 5], [6, 4], [7, 3]];
const SAVE_ROUND = SAVE_RING.flatMap((row, y) => [...row].flatMap((bit, x) => (bit === "#" ? [[x, y]] : [])))
  .sort((a, b) => fromNoon(a) - fromNoon(b));
const SAVE_INSIDE = SAVE_RING.flatMap((row, y) => {
  const [first, last] = [row.indexOf("#"), row.lastIndexOf("#")];
  return [...row].flatMap((_, x) => (x > first && x < last ? [[x, y]] : []));
}).filter(([, y]) => y > 0 && y < 8);
const SHORT = new Map([
  [t("deck.no_record"), t("deck.screen.no_record")],
  [t("deck.hint"), t("deck.screen.hint")],
  [t("deck.hint_empty"), t("deck.screen.hint_empty")],
  [t("next_deck.hint"), t("next_deck.screen.hint")],
]);
const LABEL = rgb(94, 28, 37);
const CASE = 9;
const CASE_BESIDE = 5;
const CASE_CORNER = 4;
const CASE_SHADOW = 2;
const LID_TOP = CASE + 4;
const LID_GAP = 6;
const LID_LEFT_BESIDE = CASE_BESIDE + 2;
const LID_GAP_BESIDE = 4;
const LID_LEAST = 72;
const UNIT_MOST = 2;
const HEAD = 16;
const HEAD_BEND = (30 * Math.PI) / 180;
const SEPARATOR = "  •  ";
const SCROLL_CELLS_S = 12;
const SCROLL_PAUSE_S = 2;
const BLINK_MS = 450;
const SCROLL_MS = 1000 / SCROLL_CELLS_S;
const SNAP_EPS = 0.05;
const GRID = { font: '300px "VT323"', unit: 24 };
const TURN_MS = 1800;
const TURN_STEPS = 64;
const TURNING = ["playing", "loading"];
const COVER_CROP = 0.7;
const PALETTE = 10;
const PALETTE_PASSES = 8;
const RIM_LIGHT = [198, 186, 166];
const LABEL_CANVAS = "position: absolute; pointer-events: none; image-rendering: pixelated";
const LETTERED = 96;
const LETTER = 0.4;
const SWING_MS = 1000;
const SWING = [0.35, 0.7, 0.25, 1];
const CLEAR_MS = 350;
const CLEAR = [0.25, 0.1, 0.25, 1];
const GROW_MS = 500;
const GROW = [0.2, 0.8, 0.2, 1];
const GROWN_FROM = 0.94;
const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");

/** @type {Readonly<Record<string, readonly string[]>>} */
const FACE = {
  "0": [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
  "1": [".#.", "##.", ".#.", ".#.", ".#.", ".#.", "###"],
  "2": [".###.", "#...#", "....#", "...#.", "..#..", ".#...", "#####"],
  "3": ["####.", "....#", "....#", ".###.", "....#", "....#", "####."],
  "4": ["...#.", "..##.", ".#.#.", "#..#.", "#####", "...#.", "...#."],
  "5": ["#####", "#....", "####.", "....#", "....#", "#...#", ".###."],
  "6": ["..##.", ".#...", "#....", "####.", "#...#", "#...#", ".###."],
  "7": ["#####", "....#", "...#.", "..#..", ".#...", ".#...", ".#..."],
  "8": [".###.", "#...#", "#...#", ".###.", "#...#", "#...#", ".###."],
  "9": [".###.", "#...#", "#...#", ".####", "....#", "...#.", ".##.."],
  A: [".###.", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
  B: ["####.", "#...#", "#...#", "####.", "#...#", "#...#", "####."],
  C: [".###.", "#...#", "#....", "#....", "#....", "#...#", ".###."],
  D: ["####.", "#...#", "#...#", "#...#", "#...#", "#...#", "####."],
  E: ["#####", "#....", "#....", "####.", "#....", "#....", "#####"],
  F: ["#####", "#....", "#....", "####.", "#....", "#....", "#...."],
  G: [".###.", "#...#", "#....", "#.###", "#...#", "#...#", ".####"],
  H: ["#...#", "#...#", "#...#", "#####", "#...#", "#...#", "#...#"],
  I: ["###", ".#.", ".#.", ".#.", ".#.", ".#.", "###"],
  J: ["..###", "...#.", "...#.", "...#.", "#..#.", "#..#.", ".##.."],
  K: ["#...#", "#..#.", "#.#..", "##...", "#.#..", "#..#.", "#...#"],
  L: ["#....", "#....", "#....", "#....", "#....", "#....", "#####"],
  M: ["#...#", "##.##", "#.#.#", "#.#.#", "#...#", "#...#", "#...#"],
  N: ["#...#", "##..#", "#.#.#", "#..##", "#...#", "#...#", "#...#"],
  O: [".###.", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
  P: ["####.", "#...#", "#...#", "####.", "#....", "#....", "#...."],
  Q: [".###.", "#...#", "#...#", "#...#", "#.#.#", "#..#.", ".##.#"],
  R: ["####.", "#...#", "#...#", "####.", "#.#..", "#..#.", "#...#"],
  S: [".###.", "#...#", "#....", ".###.", "....#", "#...#", ".###."],
  T: ["#####", "..#..", "..#..", "..#..", "..#..", "..#..", "..#.."],
  U: ["#...#", "#...#", "#...#", "#...#", "#...#", "#...#", ".###."],
  V: ["#...#", "#...#", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
  W: ["#...#", "#...#", "#...#", "#.#.#", "#.#.#", "##.##", "#...#"],
  X: ["#...#", "#...#", ".#.#.", "..#..", ".#.#.", "#...#", "#...#"],
  Y: ["#...#", "#...#", ".#.#.", "..#..", "..#..", "..#..", "..#.."],
  Z: ["#####", "....#", "...#.", "..#..", ".#...", "#....", "#####"],
  a: [".....", ".....", ".###.", "....#", ".####", "#...#", ".####"],
  b: ["#....", "#....", "####.", "#...#", "#...#", "#...#", "####."],
  c: ["....", "....", ".###", "#...", "#...", "#...", ".###"],
  d: ["....#", "....#", ".####", "#...#", "#...#", "#...#", ".####"],
  e: [".....", ".....", ".###.", "#...#", "#####", "#....", ".###."],
  f: ["..##", ".#..", "###.", ".#..", ".#..", ".#..", ".#.."],
  g: [".....", ".....", ".####", "#...#", "#...#", "#...#", ".####", "....#", ".###."],
  h: ["#....", "#....", "####.", "#...#", "#...#", "#...#", "#...#"],
  i: [".#.", "...", "##.", ".#.", ".#.", ".#.", "###"],
  j: ["..#", "...", ".##", "..#", "..#", "..#", "..#", "#.#", ".#."],
  k: ["#...", "#...", "#..#", "#.#.", "##..", "#.#.", "#..#"],
  l: ["##.", ".#.", ".#.", ".#.", ".#.", ".#.", "###"],
  m: [".....", ".....", "##.#.", "#.#.#", "#.#.#", "#.#.#", "#.#.#"],
  n: [".....", ".....", "####.", "#...#", "#...#", "#...#", "#...#"],
  o: [".....", ".....", ".###.", "#...#", "#...#", "#...#", ".###."],
  p: [".....", ".....", "####.", "#...#", "#...#", "#...#", "####.", "#....", "#...."],
  q: [".....", ".....", ".####", "#...#", "#...#", "#...#", ".####", "....#", "....#"],
  r: ["....", "....", "#.##", "##..", "#...", "#...", "#..."],
  s: ["....", "....", ".###", "#...", ".##.", "...#", "###."],
  t: [".#..", ".#..", "###.", ".#..", ".#..", ".#..", "..##"],
  u: [".....", ".....", "#...#", "#...#", "#...#", "#...#", ".####"],
  v: [".....", ".....", "#...#", "#...#", "#...#", ".#.#.", "..#.."],
  w: [".....", ".....", "#...#", "#...#", "#.#.#", "#.#.#", ".#.#."],
  x: [".....", ".....", "#...#", ".#.#.", "..#..", ".#.#.", "#...#"],
  y: [".....", ".....", "#...#", "#...#", "#...#", "#...#", ".####", "....#", ".###."],
  z: [".....", ".....", "#####", "...#.", "..#..", ".#...", "#####"],
  " ": ["...", "...", "...", "...", "...", "...", "..."],
  ".": [".", ".", ".", ".", ".", ".", "#"],
  ",": ["..", "..", "..", "..", "..", "..", ".#", ".#", "#."],
  ":": [".", ".", "#", ".", ".", "#", "."],
  ";": ["..", "..", ".#", "..", "..", ".#", "#."],
  "-": ["....", "....", "....", "####", "....", "....", "...."],
  "–": [".....", ".....", ".....", "#####", ".....", ".....", "....."],
  "—": ["......", "......", "......", "######", "......", "......", "......"],
  "|": ["#", "#", "#", "#", "#", "#", "#", "#", "#"],
  "/": ["....#", "...#.", "...#.", "..#..", ".#...", ".#...", "#...."],
  "(": ["..#", ".#.", "#..", "#..", "#..", ".#.", "..#"],
  ")": ["#..", ".#.", "..#", "..#", "..#", ".#.", "#.."],
  "[": ["##", "#.", "#.", "#.", "#.", "#.", "##"],
  "]": ["##", ".#", ".#", ".#", ".#", ".#", "##"],
  "!": ["#", "#", "#", "#", "#", ".", "#"],
  "?": [".###.", "#...#", "....#", "...#.", "..#..", ".....", "..#.."],
  "'": ["#", "#", ".", ".", ".", ".", "."],
  "’": [".#", "#.", "..", "..", "..", "..", ".."],
  "\"": ["#.#", "#.#", "...", "...", "...", "...", "..."],
  "&": [".##..", "#..#.", "#.#..", ".#...", "#.#.#", "#..#.", ".##.#"],
  "+": [".....", "..#..", "..#..", "#####", "..#..", "..#..", "....."],
  "=": [".....", ".....", "#####", ".....", "#####", ".....", "....."],
  "*": [".....", "#.#.#", ".###.", "#####", ".###.", "#.#.#", "....."],
  "#": [".#.#.", "#####", ".#.#.", ".#.#.", "#####", ".#.#.", "....."],
  "%": ["##..#", "##..#", "...#.", "..#..", ".#...", "#..##", "#..##"],
  _: [".....", ".....", ".....", ".....", ".....", ".....", ".....", "#####"],
  "@": [".###.", "#...#", "#.###", "#.#.#", "#.###", "#....", ".###."],
  "•": ["...", "...", ".#.", "###", ".#.", "...", "..."],
  "·": [".", ".", ".", "#", ".", ".", "."],
  "~": [".....", ".....", ".#..#", "#.##.", ".....", ".....", "....."],
  $: [".###.", "#.#.#", "#.#..", ".###.", "..#.#", "#.#.#", ".###."],
  "<": ["...#", "..#.", ".#..", "#...", ".#..", "..#.", "...#"],
  ">": ["#...", ".#..", "..#.", "...#", "..#.", ".#..", "#..."],
  "⋯": [".....", ".....", ".....", ".....", "#.#.#", ".....", "....."],
};
/** @type {Readonly<Record<string, readonly string[]>>} */
const DIACRITICS = {
  "\u0301": ["..#", ".#."],
  "\u0300": ["#..", ".#."],
  "\u0302": [".#.", "#.#"],
  "\u0303": [".#.#", "#.#."],
  "\u0308": ["#.#"],
};
/** @type {Readonly<Record<string, string>>} */
const ACCENTS = {
  "á": "a\u0301",
  "à": "a\u0300",
  "â": "a\u0302",
  "ã": "a\u0303",
  "ä": "a\u0308",
  "é": "e\u0301",
  "è": "e\u0300",
  "ê": "e\u0302",
  "ë": "e\u0308",
  "í": "i\u0301",
  "ì": "i\u0300",
  "î": "i\u0302",
  "ï": "i\u0308",
  "ó": "o\u0301",
  "ò": "o\u0300",
  "ô": "o\u0302",
  "õ": "o\u0303",
  "ö": "o\u0308",
  "ú": "u\u0301",
  "ù": "u\u0300",
  "û": "u\u0302",
  "ü": "u\u0308",
  "ñ": "n\u0303",
  "Á": "A\u0301",
  "À": "A\u0300",
  "Â": "A\u0302",
  "Ã": "A\u0303",
  "Ä": "A\u0308",
  "É": "E\u0301",
  "Ê": "E\u0302",
  "Í": "I\u0301",
  "Ó": "O\u0301",
  "Ô": "O\u0302",
  "Õ": "O\u0303",
  "Ö": "O\u0308",
  "Ú": "U\u0301",
  "Ü": "U\u0308",
  "Ñ": "N\u0303",
};
/** @type {Readonly<Record<string, readonly string[]>>} */
const ICONS = {
  previous: ["##.....#", "##....##", "##...###", "##..####", "##.#####", "##.#####", "##..####", "##...###", "##....##", "##.....#"],
  next: ["#.....##", "##....##", "###...##", "####..##", "#####.##", "#####.##", "####..##", "###...##", "##....##", "#.....##"],
  play: ["#..........", "###........", "####.......", "######.....", "#######....", "#########..", "##########.", "###########", "##########.", "#########..", "#######....", "######.....", "####.......", "###........", "#.........."],
  pause: ["###...###", "###...###", "###...###", "###...###", "###...###", "###...###", "###...###", "###...###", "###...###", "###...###", "###...###", "###...###", "###...###"],
  shuffle: ["........#..", ".........#.", "###...#####", "...#.#...#.", "....#......", "...#.#...#.", "###...#####", ".........#.", "........#.."],
  repeat: [".......#...", ".########..", "#......#...", "#.........#", "...#......#", "..########.", "...#......."],
};
/** @type {Readonly<Record<string, readonly string[]>>} */
const PLAQUE_FACE = {
  A: ["....###....", "...#####...", "..###.###..", "..###.###..", ".###...###.", ".###...###.", ".#########.", ".#########.", "###.....###", "###.....###", "###.....###"],
  B: ["########.", "#########", "###...###", "###...###", "########.", "########.", "###...###", "###...###", "###...###", "#########", "########."],
};
const PLAQUE_TONES = [rgb(250, 222, 180), rgb(255, 240, 214), rgb(222, 182, 132), rgb(236, 200, 152)];
const NAMEPLATE = ["RITMELLI", "33 / 45 RPM"];
/**
 * The name on the nameplate, in letters 5 cells high with strokes 2 cells wide.
 * @type {Face}
 */
const NAME_FACE = {
  R: ["####.", "##.##", "####.", "##.#.", "##.##"],
  I: ["##", "##", "##", "##", "##"],
  T: ["######", "..##..", "..##..", "..##..", "..##.."],
  M: ["##...##", "###.###", "##.#.##", "##...##", "##...##"],
  E: ["#####", "##...", "####.", "##...", "#####"],
  L: ["##...", "##...", "##...", "##...", "#####"],
};
/**
 * The speeds on the nameplate, in letters 5 cells high with strokes 1 cell wide.
 * @type {Face}
 */
const SPEED_FACE = {
  "3": ["###", "..#", ".##", "..#", "###"],
  "4": ["#.#", "#.#", "###", "..#", "..#"],
  "5": ["###", "#..", "###", "..#", "###"],
  "/": ["..#", "..#", ".#.", "#..", "#.."],
  R: ["##.", "#.#", "##.", "#.#", "#.#"],
  P: ["##.", "#.#", "##.", "#..", "#.."],
  M: ["#...#", "##.##", "#.#.#", "#...#", "#...#"],
  " ": [".."],
};
const NAMEPLATE_HIGH = 22;
const NAMEPLATE_GAP = 10;
const NAMEPLATE_SHADOW = 2;
const NAMEPLATE_LINE = rgb(198, 182, 156);
const NAMEPLATE_SPEEDS = rgb(48, 34, 26);
const LETTERING_SIZE = 0.024;
const LETTERING_MOST = 10;
const LETTERING_GAP = 2;
/**
 * How much wider than its lid the turntable of the phone is, in cells: both are 5 by 4, and the lid sits LID_TOP under
 * its top and LID_TOP over its shadow. The one-deck desk sizes the letters of its nameplate to a turntable as wide
 * around its lid.
 */
const LID_ROOM = (2 * LID_TOP + CASE_SHADOW) * 1.25;
const MAT_WORD = "ritmelli";
const MAT_INK = rgb(238, 227, 207, 51);
/**
 * How far above the spindle the middle of the word on the mat sits, as a share of the radius of the mat: v0.7.0 raised
 * it 11 % of the width of its turntable, whose mat had a radius of 36 % of that width less 2.3 %.
 */
const MAT_RISE = 11 / (36 - 2.3);

/** @type {Map<string, Glyph>} */
const glyphs = new Map();
/** @type {Glyph} */
const NONE = { advance: 1, width: 0, height: 0, dx: 0, dy: 0, bits: new Uint8Array(0) };
let gridReady = false;
/** @type {CanvasRenderingContext2D | null} */
let reader = null;

/** @param {string} letter */
function gridGlyph(letter) {
  const key = "v" + letter;
  const kept = glyphs.get(key);
  if (kept) return kept;
  if (!gridReady) return NONE;
  reader ??= /** @type {CanvasRenderingContext2D} */ (
    Object.assign(document.createElement("canvas"), { width: 1000, height: 800 }).getContext("2d", { willReadFrequently: true })
  );
  const u = GRID.unit, ox = 300, oy = 500;
  reader.clearRect(0, 0, 1000, 800);
  reader.font = GRID.font;
  reader.fillStyle = "#fff";
  reader.textBaseline = "alphabetic";
  reader.fillText(letter, ox, oy);
  const m = reader.measureText(letter), advance = Math.max(1, Math.round(m.width / u));
  const l = Math.round(ox - m.actualBoundingBoxLeft), t = Math.round(oy - m.actualBoundingBoxAscent);
  const r = Math.round(ox + m.actualBoundingBoxRight), b = Math.round(oy + m.actualBoundingBoxDescent);
  const nx = Math.max(0, Math.round((r - l) / u)), ny = Math.max(0, Math.round((b - t) / u));
  const glyph = { advance, width: nx, height: ny, dx: Math.round((l - ox) / u), dy: Math.round((t - oy) / u), bits: new Uint8Array(nx * ny) };
  if (nx && ny) {
    const W = nx * u, data = reader.getImageData(l, t, W, ny * u).data;
    for (let j = 0; j < ny; j++) for (let i = 0; i < nx; i++) {
      let on = 0;
      for (let sy = 0; sy < 4; sy++) for (let sx = 0; sx < 4; sx++) {
        const px = Math.floor(i * u + ((sx + 0.5) * u) / 4), py = Math.floor(j * u + ((sy + 0.5) * u) / 4);
        if (data[(py * W + px) * 4 + 3] > 127) on++;
      }
      glyph.bits[j * nx + i] = on >= 8 ? 1 : 0;
    }
  }
  glyphs.set(key, glyph);
  return glyph;
}

/**
 * The 5x7 face: capitals 7 cells high, an x 5, descenders 2 more; in bold, a cell also lights the one on its right
 * when the cell two to the right is dark; an accent is a mark over the letter, and the digits of the times sit in a
 * fixed step of 5.
 * @param {string} letter
 * @param {boolean} tabular
 * @param {boolean} bold
 * @returns {Glyph | null}
 */
function faceGlyph(letter, tabular, bold) {
  const key = "5" + (bold ? "b" : "") + (tabular ? "t" : "") + letter;
  const kept = glyphs.get(key);
  if (kept) return kept;
  let rows = FACE[letter], cedilla = false;
  /** @type {readonly string[] | undefined} */
  let mark;
  if (!rows && ACCENTS[letter]) [rows, mark] = [FACE[ACCENTS[letter][0]], DIACRITICS[ACCENTS[letter][1]]];
  if (!rows && (letter === "ç" || letter === "Ç")) [rows, cedilla] = [FACE[letter === "ç" ? "c" : "C"], true];
  if (!rows) return null;
  const w0 = rows[0].length, capital = letter === letter.toUpperCase() && letter !== letter.toLowerCase();
  const top = mark && capital ? -2 : 0;
  const W = w0 + Number(bold), H = Math.max(rows.length, cedilla ? 9 : 0) - top;
  const bits = new Uint8Array(W * H);
  rows.forEach((row, j) => [...row].forEach((bit, i) => {
    if (bit !== "#") return;
    bits[(j - top) * W + i] = 1;
    if (!bold) return;
    if ((i + 2 >= w0 || row[i + 2] !== "#") && (i + 1 >= w0 || row[i + 1] !== "#")) bits[(j - top) * W + i + 1] = 1;
  }));
  if (mark) {
    const mx = Math.floor((w0 - mark[0].length) / 2), my = capital ? 0 : mark.length === 1 ? 1 : 0;
    if (!capital) bits.fill(0, 0, 2 * W);
    mark.forEach((row, j) => [...row].forEach((bit, i) => {
      if (bit === "#") bits[(my + j) * W + mx + i] = 1;
    }));
  }
  if (cedilla) {
    const cx = Math.floor(w0 / 2);
    bits[(7 - top) * W + cx] = 1;
    bits[(8 - top) * W + cx - 1] = 1;
  }
  let glyph = { advance: W + 1, width: W, height: H, dx: 0, dy: top - 7, bits };
  if (tabular && /[0-9]/.test(letter) && w0 < 5) {
    const Wt = 6, o = Math.floor((5 - w0) / 2), wide = new Uint8Array(Wt * H);
    for (let j = 0; j < H; j++) for (let i = 0; i < W; i++) wide[j * Wt + i + o] = bits[j * W + i];
    glyph = { advance: Wt + 1, width: Wt, height: H, dx: 0, dy: top - 7, bits: wide };
  }
  glyphs.set(key, glyph);
  return glyph;
}

/**
 * @param {string} letter
 * @param {boolean} tabular
 * @param {boolean} [bold]
 */
const glyphOf = (letter, tabular, bold = true) => faceGlyph(letter, tabular, bold) ?? gridGlyph(letter);

/**
 * @param {string} text
 * @param {boolean} tabular
 * @param {boolean} [bold]
 */
const widthOf = (text, tabular, bold = true) =>
  [...text].reduce((cells, letter) => cells + glyphOf(letter, tabular, bold).advance, 0);

/**
 * @param {Brush} brush
 * @param {string} text
 * @param {boolean} tabular
 * @param {number} x
 * @param {number} baseline
 * @param {number} color
 * @param {{shadow?: number, clip?: Box, bold?: boolean}} [options]
 */
function write(brush, text, tabular, x, baseline, color, { shadow, clip, bold = true } = {}) {
  /**
   * @param {number} tone
   * @param {number} down
   */
  const pass = (tone, down) => {
    let pen = x;
    for (const letter of text) {
      const g = glyphOf(letter, tabular, bold);
      for (let j = 0; j < g.height; j++) for (let i = 0; i < g.width; i++) {
        const X = pen + g.dx + i, Y = baseline + g.dy + j + down;
        if (!g.bits[j * g.width + i] || (clip && (X < clip.x0 || X >= clip.x1 || Y < clip.y0 || Y >= clip.y1))) continue;
        dot(brush, X, Y, tone);
      }
      pen += g.advance;
    }
  };
  if (shadow !== undefined) pass(shadow, 1);
  pass(color, 0);
}

/**
 * @param {Brush} brush
 * @param {number} x0
 * @param {number} y0
 * @param {number} x1
 * @param {number} y1
 * @param {number} color
 */
function fill(brush, x0, y0, x1, y1, color) {
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) dot(brush, x, y, color);
}

/**
 * A box with its outline, its corners in steps of `step`, the light on the top and the left and the shade at the
 * bottom and the right.
 * @param {Brush} brush
 * @param {number} x0
 * @param {number} y0
 * @param {number} x1
 * @param {number} y1
 * @param {number} face
 * @param {number} light
 * @param {number} shade
 * @param {number} [step]
 */
function box(brush, x0, y0, x1, y1, face, light, shade, step = 1) {
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
    const dx = Math.min(x - x0, x1 - 1 - x), dy = Math.min(y - y0, y1 - 1 - y);
    if (dx + dy < step) continue;
    if (dx + dy === step || dx === 0 || dy === 0) {
      dot(brush, x, y, OUTLINE);
      continue;
    }
    const lit = x - x0 === 1 || y - y0 === 1 || (dx + dy === step + 1 && x - x0 < 3 && y - y0 < 3);
    const shaded = x1 - 1 - x === 1 || y1 - 1 - y === 1;
    dot(brush, x, y, shaded ? shade : lit ? light : face);
  }
}

/**
 * @param {Brush} brush
 * @param {number} x0
 * @param {number} y0
 * @param {number} x1
 * @param {number} y1
 * @param {number} dx
 * @param {number} dy
 * @param {number} [step]
 */
export function boxShadow(brush, x0, y0, x1, y1, dx, dy, step = 1) {
  for (let y = y0 + dy; y < y1 + dy; y++) for (let x = x0 + dx; x < x1 + dx; x++) {
    const qx = x - dx, qy = y - dy;
    if (Math.min(qx - x0, x1 - 1 - qx) + Math.min(qy - y0, y1 - 1 - qy) < step) continue;
    const inside = x >= x0 && x < x1 && y >= y0 && y < y1 && Math.min(x - x0, x1 - 1 - x) + Math.min(y - y0, y1 - 1 - y) >= step;
    if (!inside) dot(brush, x, y, SHADOW);
  }
}

/**
 * @param {Brush} brush
 * @param {number} x0
 * @param {number} y0
 * @param {number} R
 * @param {Shade} shade
 * @param {[number, number]} [shadow]
 */
function disc(brush, x0, y0, R, shade, shadow) {
  for (let y = Math.floor(y0 - R - 2); y <= Math.ceil(y0 + R + 3); y++) for (let x = Math.floor(x0 - R - 2); x <= Math.ceil(x0 + R + 3); x++) {
    const dx = x + 0.5 - x0, dy = y + 0.5 - y0, r = Math.hypot(dx, dy);
    if (r > R + 1) {
      if (shadow && Math.hypot(dx - shadow[0], dy - shadow[1]) <= R + 1) dot(brush, x, y, SHADOW);
    } else dot(brush, x, y, r > R ? OUTLINE : shade(dx, dy, r));
  }
}

/**
 * A sphere in three masses: the small light at the top left, the half tone and the crescent of shade at the bottom
 * right.
 * @param {number} face
 * @param {number} light
 * @param {number} shade
 * @param {number} R
 * @param {number} lightR
 * @param {number} toCorner
 * @returns {Shade}
 */
const sphere = (face, light, shade, R, lightR, toCorner) => (dx, dy) => {
  const r = Math.hypot(dx, dy), k = (dx + dy) / (r * Math.SQRT2 || 1);
  if (Math.hypot(dx + R * toCorner, dy + R * toCorner) < lightR) return light;
  if ((r > R - 1.7 && k > 0.25) || (dx + dy) / R > 1.05) return shade;
  return face;
};

/**
 * @param {Brush} brush
 * @param {readonly string[]} rows
 * @param {number} x
 * @param {number} y
 * @param {number} color
 */
function stamp(brush, rows, x, y, color) {
  rows.forEach((row, j) => [...row].forEach((bit, i) => {
    if (bit === "#") dot(brush, x + i, y + j, color);
  }));
}

/**
 * @param {Brush} brush
 * @param {string} name
 * @param {number} cx
 * @param {number} cy
 * @param {number} color
 */
function icon(brush, name, cx, cy, color) {
  const rows = ICONS[name];
  stamp(brush, rows, Math.round(cx - rows[0].length / 2), Math.round(cy - rows.length / 2), color);
}

/**
 * @param {Box} lid the lid in cells, 100 by 80 of its units
 * @param {boolean} record
 * @returns {Turntable}
 */
function turntableOf(lid, record) {
  const uc = (lid.x1 - lid.x0) / 100, tx0 = lid.x0, ty0 = lid.y0;
  const Rp = 38.25 * uc + 2, Rr = Rp - 9, Rl = Rr * 0.4;
  return {
    cx: Math.round(tx0 + 40 * uc + 6), cy: Math.round(ty0 + 40 * uc), Rp, Rr, Rf: Rp * 0.935, Rl, Ri: Rl - 2, record,
    Px: Math.round(tx0 + 88 * uc + 5) + 0.5, Py: Math.round(ty0 + 12 * uc) + 0.5, L: 62.8 * uc, Rb: Math.round(7.1 * uc) - 0.5,
    Dy: ty0 + 58 * uc,
  };
}

/**
 * @param {number} a
 * @param {number} b
 * @param {number} [c]
 */
export const hash = (a, b, c = 0) => {
  const h = Math.sin(a * 12.9898 + b * 78.233 + c * 37.719) * 43758.5453;
  return h - Math.floor(h);
};

/**
 * The wood of the case, `rim` cells around the plate: the outline with corners in steps of 4, the light on the top and
 * the left, the shade at the bottom and the right, the grain in short strokes along each side, and the dark line where
 * the plate sits; then the cream plate, with the shade of the wood on its top and left.
 * @param {Brush} brush
 * @param {number} W
 * @param {number} H
 * @param {number} rim
 */
function woodCase(brush, W, H, rim) {
  const x0 = rim, y0 = rim, x1 = W - rim, y1 = H - rim;
  /**
   * @param {number} x
   * @param {number} y
   */
  const onPlate = (x, y) => x >= x0 && x < x1 && y >= y0 && y < y1 && Math.min(x - x0, x1 - 1 - x) + Math.min(y - y0, y1 - 1 - y) >= 3;
  for (let y = 0; y < H; y++) for (let x = 0; x < W; x++) {
    const ex = Math.min(x, W - 1 - x), ey = Math.min(y, H - 1 - y);
    if (ex + ey < CASE_CORNER || onPlate(x, y)) continue;
    const near = [[1, 0], [-1, 0], [0, 1], [0, -1], [1, 1], [-1, -1], [1, -1], [-1, 1]].some(([a, b]) => onPlate(x + a, y + b));
    let color;
    if (ex + ey === CASE_CORNER || ex === 0 || ey === 0) color = OUTLINE;
    else if (near) color = OUTLINE_SOFT;
    else if (ex + ey === CASE_CORNER + 1) {
      const lit = (x < W / 2 && y < H / 2) || (x < W / 2 && y > H / 2 && ex === 1) || (y < H / 2 && x > W / 2 && ey === 1);
      color = lit ? WOOD[0] : WOOD[8];
    } else if (x === 1 || y === 1) color = WOOD[0];
    else if (x === W - 2 || y === H - 2) color = WOOD[8];
    else {
      const along = ey < ex, at = along ? x : y, depth = along ? ey : ex;
      const stroke = Math.floor((at + hash(depth, along ? 1 : 2) * 9) / (4 + Math.floor(hash(depth, 7) * 5)));
      const v = hash(depth, stroke, along ? 3 : 4);
      color = v < 0.2 ? WOOD[5] : v < 0.3 ? WOOD[3] : v < 0.36 ? WOOD[6] : WOOD[4];
      if (along ? y > H / 2 : x > W / 2) {
        if (depth === 2 || depth === 3) color = v < 0.3 ? WOOD[5] : WOOD[8];
        else if (depth >= rim - 3) color = v < 0.3 ? WOOD[3] : WOOD[4];
      } else if (depth === 2 || depth === 3) color = v < 0.3 ? WOOD[1] : WOOD[2];
    }
    dot(brush, x, y, color);
  }
  for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) {
    if (!onPlate(x, y)) continue;
    let color = x % 2 === 0 ? PLATE.grain : PLATE.base;
    if (!onPlate(x - 1, y) || !onPlate(x, y - 1)) color = PLATE.shade;
    else if (!onPlate(x + 1, y) || !onPlate(x, y + 1)) color = PLATE.light;
    dot(brush, x, y, color);
  }
}

/**
 * @param {Brush} brush
 * @param {number} x
 * @param {number} y
 */
function screw(brush, x, y) {
  const rows = ["..###..", ".#hhm#.", "#hhmxm#", "#hmxls#", "#mxlss#", ".#mss#.", "..###.."];
  /** @type {Record<string, number>} */
  const tones = { "#": OUTLINE, h: rgb(250, 246, 236), m: rgb(206, 198, 184), s: rgb(150, 140, 126), x: rgb(62, 52, 46), l: rgb(236, 230, 218) };
  rows.forEach((row, j) => [...row].forEach((bit, i) => {
    if (bit !== ".") dot(brush, x + i, y + j, tones[bit]);
  }));
  rows.forEach((row, j) => [...row].forEach((bit, i) => {
    const under = rows[j + 1]?.[i + 1];
    if (bit !== "." && (!under || under === ".")) dot(brush, x + i + 1, y + j + 1, SHADOW_SOFT);
  }));
}

/**
 * The plaque of the side, as v0.7.0 drew it at the corner of the plate: peach, 23 by 19 cells, with its corners in steps
 * of 2 and its shadow, a line inside its edge, and the letter in the middle. Where the platter of a lid that fills a
 * narrow deck comes within a cell of its shadow, it sits 4 cells to the left and 3 up, a cell from the case, so a cell
 * of the plate or more stays between it and the platter, as the stage of v0.7.0 kept them apart.
 * @param {Brush} brush
 * @param {string} letter A or B
 * @param {Turntable} g
 * @param {number} zoom
 * @param {number} rim the cells of wood of the case
 */
function plaque(brush, letter, g, zoom, rim) {
  const near = Math.hypot(g.cx * zoom - rim - 28, g.cy * zoom - rim - 24) < (g.Rp + 1) * zoom + 1;
  const [face, light, shade, line] = PLAQUE_TONES, x0 = rim + (near ? 1 : 5), y0 = rim + (near ? 1 : 4);
  const x1 = x0 + 23, y1 = y0 + 19;
  boxShadow(brush, x0, y0, x1, y1, 1, 2, 2);
  box(brush, x0, y0, x1, y1, face, light, shade, 2);
  fill(brush, x0 + 3, y0 + 2, x1 - 3, y0 + 3, line);
  fill(brush, x0 + 3, y1 - 3, x1 - 3, y1 - 2, line);
  fill(brush, x0 + 2, y0 + 3, x0 + 3, y1 - 3, line);
  fill(brush, x1 - 3, y0 + 3, x1 - 2, y1 - 3, line);
  const rows = PLAQUE_FACE[letter];
  stamp(brush, rows, x0 + Math.floor((24 - rows[0].length) / 2), y0 + 4, INK);
}

/**
 * The nameplate, as the desk of v0.7.0 drew it: cream, 22 cells high and 10 wider than its longer line, with its
 * shadow, a line inside its edge, and the name over the speeds, each line in the middle, between the columns left and
 * right, its foot on the row foot.
 * @param {Brush} brush
 * @param {number} left
 * @param {number} right
 * @param {number} foot
 */
function nameplate(brush, left, right, foot) {
  const [name, speeds] = NAMEPLATE, wide = advance(name, NAME_FACE) - 1, narrow = advance(speeds, SPEED_FACE) - 1;
  const w = Math.max(wide, narrow) + 10, x0 = Math.round((left + right - w) / 2), x1 = x0 + w, y0 = foot - NAMEPLATE_HIGH;
  boxShadow(brush, x0, y0, x1, foot, 1, 2);
  box(brush, x0, y0, x1, foot, CREAM.base, CREAM.light, CREAM.shade);
  fill(brush, x0 + 2, y0 + 2, x1 - 2, y0 + 3, NAMEPLATE_LINE);
  fill(brush, x0 + 2, foot - 3, x1 - 2, foot - 2, NAMEPLATE_LINE);
  fill(brush, x0 + 2, y0 + 3, x0 + 3, foot - 3, NAMEPLATE_LINE);
  fill(brush, x1 - 3, y0 + 3, x1 - 2, foot - 3, NAMEPLATE_LINE);
  engrave(brush, name, NAME_FACE, x0 + Math.floor((w - wide) / 2), y0 + 10, INK);
  engrave(brush, speeds, SPEED_FACE, x0 + Math.floor((w - narrow) / 2), y0 + 17, NAMEPLATE_SPEEDS);
}

/**
 * The platter: the dark side under it, the short shadow, the outline, the rim lit on its top and left arc; with a
 * record, the vinyl with its grooves, the light in two wedges and the label; with none, the bare mat, and with `word`
 * the word ritmelli faded on it above the spindle, as the stage of v0.7.0 wrote it. Then the spindle, the strobe
 * marks, the base of the pivot and the rest.
 * @param {Brush} brush
 * @param {Turntable} g
 * @param {boolean} word
 */
function platter(brush, g, word) {
  const { cx, cy, Rp, Rr, Rl, Ri, record } = g;
  const inner = record ? Rr : g.Rf;
  for (let y = Math.floor(cy - Rp - 2); y <= Math.ceil(cy + Rp + 6); y++) for (let x = Math.floor(cx - Rp - 2); x <= Math.ceil(cx + Rp + 4); x++) {
    const dx = x + 0.5 - cx, dy = y + 0.5 - cy, r = Math.hypot(dx, dy);
    if (r > Rp) {
      const lip = Math.hypot(dx, dy - 1);
      if (lip <= Rp) dot(brush, x, y, rgb(80, 72, 66));
      else if (lip <= Rp + 1 || r <= Rp + 1) dot(brush, x, y, OUTLINE);
      else if (Math.hypot(dx - 1, dy - 3) <= Rp + 1) dot(brush, x, y, SHADOW);
    } else if (r > inner + 1) dot(brush, x, y, r > Rp - 1 && dx + dy < -0.35 * r ? rgb(100, 94, 90) : rgb(36, 33, 31));
    else if (r > inner) dot(brush, x, y, OUTLINE);
    else if (!record) dot(brush, x, y, mat(g, dx, dy, r));
    else if (r <= Ri) dot(brush, x, y, LABEL);
    else if (r <= Rl - 1) dot(brush, x, y, dx + dy < 0 ? rgb(198, 186, 166) : rgb(156, 144, 126));
    else if (r <= Rl) dot(brush, x, y, OUTLINE);
    else dot(brush, x, y, vinyl(dx, dy, r, Rl, inner));
  }
  if (word && !record) {
    const x = Math.round(cx - (widthOf(MAT_WORD, false, false) - 1) / 2), baseline = Math.round(cy - MAT_RISE * g.Rf + 3.5);
    write(brush, MAT_WORD, false, x, baseline, MAT_INK, { bold: false });
  }
  const ex0 = Math.round(cx) - 3, ey0 = Math.round(cy) - 3;
  /** @type {Record<string, number>} */
  const steel = { "#": OUTLINE, h: rgb(248, 244, 234), l: rgb(212, 205, 190), s: rgb(140, 128, 110), z: record ? rgb(10, 9, 8) : rgb(18, 30, 24) };
  [".####..", "#hlll#.", "#llls#z", "#llss#z", "#lsss#z", ".####z.", "..zzz.."].forEach((row, j) => [...row].forEach((bit, i) => {
    if (bit !== ".") dot(brush, ex0 + i, ey0 + j, steel[bit]);
  }));
  strobe(brush, cx, cy, (inner + Rp) / 2);
  disc(brush, g.Px, g.Py, g.Rb, (dx, dy, r) => r > 8 && r <= 9 ? rgb(140, 128, 110)
    : Math.hypot(dx + 1.6, dy + 1.6) > g.Rb - 0.2 ? rgb(184, 175, 158)
    : Math.hypot(dx - 1.3, dy - 1.3) > g.Rb - 0.3 ? rgb(248, 244, 234) : r <= 8 ? rgb(224, 217, 203) : rgb(212, 205, 190), [1, 2]);
  rest(brush, g);
}

/**
 * @param {Turntable} g
 * @param {number} dx
 * @param {number} dy
 * @param {number} r
 */
function mat(g, dx, dy, r) {
  const f = r / g.Rf;
  let a = (Math.atan2(dx, -dy) * 180) / Math.PI;
  if (a < 0) a += 360;
  const da = Math.min(Math.abs(a - 315), 360 - Math.abs(a - 315));
  const hw = 0.09 * Math.max(0, 1 - (da / 23) ** 2), dr = Math.abs(f - 0.81), arc = dr < hw;
  const groove = [0.57, 0.7, 0.82].some((q) => Math.abs(r - q * g.Rf) < 0.5);
  let color = f > 0.9 ? rgb(25, 42, 34) : rgb(33, 55, 45);
  if (arc && dr < hw * 0.6 && da <= 15) color = rgb(52, 82, 68);
  else if (arc) color = rgb(43, 69, 57);
  if (groove) color = arc ? rgb(60, 92, 77) : rgb(41, 67, 56);
  return color;
}

/**
 * @param {number} dx
 * @param {number} dy
 * @param {number} r
 * @param {number} Rl
 * @param {number} inner
 */
function vinyl(dx, dy, r, Rl, inner) {
  const groove = Math.floor(r) % 3 === 0;
  let color = groove ? rgb(24, 22, 21) : rgb(17, 15, 14);
  if (r > Rl + 1 && r < inner - 1) {
    let a = (Math.atan2(dx, -dy) * 180) / Math.PI;
    if (a < 0) a += 360;
    const da = Math.min(...[340.5, 160.5].map((m) => {
      const q = Math.abs(a - m) % 360;
      return Math.min(q, 360 - q);
    }));
    if (da <= 13) color = groove ? rgb(70, 66, 61) : rgb(57, 53, 50);
    else if (da <= 17) color = groove ? rgb(64, 60, 56) : rgb(49, 45, 42);
    else if (da <= 21) color = groove ? rgb(51, 48, 45) : rgb(37, 34, 32);
    else if (da <= 25) color = groove ? rgb(39, 36, 34) : rgb(25, 23, 21);
  }
  if (r > inner - 1 && dx + dy < -0.3 * r) color = rgb(54, 49, 45);
  return color;
}

/**
 * The strobe marks, still: 64 squares of 3 by 3 on the middle of the rim, half a step turned, an eighth worked out
 * and mirrored cell by cell on the other seven.
 * @param {Brush} brush
 * @param {number} cx
 * @param {number} cy
 * @param {number} rm
 */
function strobe(brush, cx, cy, rm) {
  const N = 64, C0 = Math.round(cx), C1 = Math.round(cy), cells = [];
  for (let k = 0; k < N / 8; k++) {
    const a = ((k + 0.5) * 2 * Math.PI) / N, i0 = Math.round(rm * Math.cos(a) - 1.5), j0 = Math.round(rm * Math.sin(a) - 1.5);
    for (let di = 0; di < 3; di++) for (let dj = 0; dj < 3; dj++) cells.push([i0 + di, j0 + dj]);
  }
  for (const [i, j] of cells) for (const [a, b] of [[i, j], [j, i]]) for (const sx of [1, -1]) for (const sy of [1, -1])
    dot(brush, C0 + (sx > 0 ? a : -1 - a), C1 + (sy > 0 ? b : -1 - b), rgb(241, 233, 216));
}

/**
 * The rest seen from above: a stepped pedestal of metal, wider than the tube, and the two light pins of the fork.
 * @param {Brush} brush
 * @param {Turntable} g
 */
function rest(brush, g) {
  const fx = Math.floor(g.Px), fy = Math.round(g.Dy) - 2;
  const x0 = fx - 6, x1 = fx + 7, y0 = fy - 3, y1 = fy + 3;
  for (let y = y0 - 1; y <= y1 + 1; y++) for (let x = x0 - 1; x <= x1 + 1; x++) {
    const ex = Math.min(x - (x0 - 1), x1 + 1 - x), ey = Math.min(y - (y0 - 1), y1 + 1 - y);
    if (ex + ey < 1) continue;
    const edge = x === x0 - 1 || x === x1 + 1 || y === y0 - 1 || y === y1 + 1 || ex + ey === 1;
    const tone = y === y0 ? rgb(248, 244, 234) : y === y1 ? rgb(186, 176, 158) : x === x0 ? rgb(236, 230, 218) : rgb(220, 213, 198);
    dot(brush, x, y, edge ? OUTLINE : tone);
  }
  for (let x = x0 + 1; x <= x1 + 2; x++) dot(brush, x, y1 + 2, SHADOW_SOFT);
  for (let y = y0 + 1; y <= y1 + 2; y++) dot(brush, x1 + 2, y, SHADOW_SOFT);
  for (const ax of [fx - 4, fx + 4]) {
    fill(brush, ax, fy - 3, ax + 1, fy + 1, rgb(240, 236, 226));
    fill(brush, ax + 1, fy - 2, ax + 2, fy + 2, rgb(172, 164, 148));
    dot(brush, ax, fy + 1, rgb(172, 164, 148));
  }
}

/**
 * Draws in cells `zoom` times wider, on a brush of their own, and lays them on the brush: the turntable of a big lid
 * keeps the arm, the rest and the strobe marks of v0.7.0 in proportion to its platter.
 * @param {Brush} brush
 * @param {number} zoom
 * @param {(brush: Brush) => void} draw
 */
function zoomed(brush, zoom, draw) {
  if (zoom === 1) return draw(brush);
  const width = Math.ceil(brush.width / zoom), height = Math.ceil(brush.height / zoom);
  const big = { cells: new Uint32Array(width * height), width, height };
  draw(big);
  big.cells.forEach((color, at) => {
    if (!(color >>> 24)) return;
    const x = (at % width) * zoom, y = Math.floor(at / width) * zoom;
    for (let j = 0; j < zoom; j++) for (let i = 0; i < zoom; i++) dot(brush, x + i, y + j, color);
  });
}

/**
 * What does not move: the shadow of the case, the case and the plate, the screws and the knob of the corners when the
 * lid and the keys leave them room, where the side of the deck shows, which no layout does now, the plaque of the side
 * in place of the upper screw and the nameplate under the keys, and the platter when the lid has room for it, with the
 * word on its bare mat but where the side shows, as v0.7.0 drew them. Under the canvas of the cover, the cells of the
 * plain label stay clear; under the printed nameplate, every cell of its box but its four corners.
 * @param {number} W
 * @param {number} H
 * @param {Turntable | null} g
 * @param {number} zoom
 * @param {boolean} corners
 * @param {Box | null} hole the canvas of the cover, in cells of the turntable
 * @param {string} letter the letter of the side where it shows, A or B, else none
 * @param {Box | null} plate the column and foot of the nameplate under the keys where the side shows, else none
 * @param {Box | null} printed the cells of the printed nameplate, else none
 * @param {number} rim the cells of wood of the case
 */
function still(W, H, g, zoom, corners, hole, letter, plate, printed, rim) {
  const brush = { cells: new Uint32Array(W * H), width: W, height: H };
  const cw = W - CASE_SHADOW, ch = H - CASE_SHADOW;
  boxShadow(brush, 0, 0, cw, ch, CASE_SHADOW, CASE_SHADOW, CASE_CORNER);
  woodCase(brush, cw, ch, rim);
  const x1 = cw - rim, y1 = ch - rim;
  if (g && letter) plaque(brush, letter, g, zoom, rim);
  else if (g) screw(brush, rim + 4, rim + 4);
  if (corners) {
    screw(brush, x1 - 11, y1 - 12);
    disc(brush, rim + 13, y1 - 13, 4.5, (dx, dy, r) =>
      r < 1.5 ? OUTLINE : sphere(rgb(228, 222, 210), rgb(255, 252, 244), rgb(176, 168, 154), 4.5, 1.1, 0.42)(dx, dy, r), [1, 2]);
  }
  if (g) zoomed(brush, zoom, (big) => platter(big, g, !letter));
  if (plate) nameplate(brush, plate.x0, plate.x1, plate.y1);
  if (hole) for (let y = hole.y0 * zoom; y < hole.y1 * zoom; y++) for (let x = hole.x0 * zoom; x < hole.x1 * zoom; x++) {
    if (brush.cells[y * W + x] === LABEL) brush.cells[y * W + x] = 0;
  }
  if (printed) for (let y = printed.y0; y < printed.y1; y++) for (let x = printed.x0; x < printed.x1; x++) {
    const corner = (x === printed.x0 || x === printed.x1 - 1) && (y === printed.y0 || y === printed.y1 - 1);
    if (!corner) brush.cells[y * W + x] = 0;
  }
  return brush.cells;
}

/**
 * The color a cell takes at `k` of the way from the color a to the color b; toward a clear cell, only its alpha goes.
 * @param {number} a
 * @param {number} b
 * @param {number} k
 */
function mixed(a, b, k) {
  const to = b >>> 24 ? b : a & 0xffffff;
  /** @param {number} shift */
  const at = (shift) => Math.round(((a >>> shift) & 255) * (1 - k) + ((to >>> shift) & 255) * k);
  return rgb(at(0), at(8), at(16), at(24));
}

/**
 * The record of g on its way in or out, as the stage of v0.7.0 showed it: what does not move without the record, and
 * over it at `opacity` the turntable with the record, its record at `size` of its size around the spindle.
 * @param {Brush} brush
 * @param {Uint32Array} bare the still cells with no record
 * @param {Uint32Array} full the still cells with the record
 * @param {Turntable} g
 * @param {number} opacity
 * @param {number} size
 */
function arriving(brush, bare, full, g, opacity, size) {
  const { cells, width, height } = brush, reach = Math.ceil(g.Rp) + 6;
  /**
   * @param {number} x
   * @param {number} y
   */
  const onRecord = (x, y) => Math.hypot(x + 0.5 - g.cx, y + 0.5 - g.cy) <= g.Rr + 1;
  cells.set(bare);
  for (let y = Math.max(0, Math.floor(g.cy - reach)); y < Math.min(height, g.cy + reach); y++) {
    for (let x = Math.max(0, Math.floor(g.cx - reach)); x < Math.min(width, g.cx + reach); x++) {
      const sx = Math.floor(g.cx + (x + 0.5 - g.cx) / size), sy = Math.floor(g.cy + (y + 0.5 - g.cy) / size), at = y * width + x;
      const over = onRecord(sx, sy) ? full[sy * width + sx] : onRecord(x, y) ? bare[at] : full[at];
      cells[at] = mixed(bare[at], over, opacity);
    }
  }
}

/**
 * @param {number} size
 */
const square = (size) => Object.assign(document.createElement("canvas"), { width: size, height: size });

/**
 * @param {HTMLCanvasElement} canvas
 * @param {boolean} [reads]
 */
const context = (canvas, reads = false) =>
  /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d", { willReadFrequently: reads }));

/**
 * The cover v0.7.0 drew on the label of the stage for a track with no picture, as a picture: the first letter of the
 * title, bold and narrow, 0.4 of the label high once the label crops the picture, on the color of its cover.
 * @param {string} ref
 * @param {string} title
 */
function lettered(ref, title) {
  const canvas = square(LETTERED), pen = context(canvas), [back, front] = coverColors(ref).colors;
  pen.fillStyle = back;
  pen.fillRect(0, 0, LETTERED, LETTERED);
  pen.font = `800 extra-condensed ${Math.round(LETTERED * COVER_CROP * LETTER)}px Archivo`;
  pen.textAlign = "center";
  pen.textBaseline = "middle";
  pen.fillStyle = front;
  pen.fillText(title.trim().charAt(0).toUpperCase(), LETTERED / 2, LETTERED / 2);
  return canvas.toDataURL();
}

/**
 * The color of the palette nearest to the pixel at `at`, by a distance that weighs green most and blue least.
 * @param {Uint8ClampedArray} pixels
 * @param {number} at
 * @param {number[][]} palette
 */
function nearest(pixels, at, palette) {
  let best = 0, least = Infinity;
  palette.forEach(([r, g, b], k) => {
    const dr = pixels[at] - r, dg = pixels[at + 1] - g, db = pixels[at + 2] - b, d = dr * dr * 0.3 + dg * dg * 0.59 + db * db * 0.11;
    if (d < least) [least, best] = [d, k];
  });
  return best;
}

/**
 * The palette of a cover: 10 colors by k-means, from 10 pixels spread over the label, in 8 passes; then each color a
 * fifth of the way to the light of the rim of the label.
 * @param {Uint8ClampedArray} pixels
 */
function paletteOf(pixels) {
  const n = pixels.length / 4;
  const palette = Array.from({ length: PALETTE }, (_, k) => {
    const at = Math.floor((k + 0.5) / PALETTE * n) * 4;
    return [pixels[at], pixels[at + 1], pixels[at + 2]];
  });
  for (let pass = 0; pass < PALETTE_PASSES; pass++) {
    const sums = palette.map(() => [0, 0, 0, 0]);
    for (let at = 0; at < pixels.length; at += 4) {
      const sum = sums[nearest(pixels, at, palette)];
      for (let q = 0; q < 3; q++) sum[q] += pixels[at + q];
      sum[3]++;
    }
    sums.forEach(([r, g, b, count], k) => {
      if (count) palette[k] = [r / count, g / count, b / count];
    });
  }
  return palette.map((color) => color.map((value, q) => value * 0.8 + RIM_LIGHT[q] * 0.2));
}

/**
 * The label of a cover: the middle square of the picture, 0.7 of its shorter side, drawn at 4 times the size of the
 * label, then at 2 times, then at its size with more contrast and saturation; and its palette when the picture lets
 * its pixels be read.
 * @param {HTMLImageElement} image
 * @param {boolean} readable
 * @param {number} radius the radius of the label, in cells
 * @returns {Label}
 */
function labelOf(image, readable, radius) {
  const size = Math.ceil(2 * radius) + 2, side = Math.min(image.naturalWidth, image.naturalHeight) * COVER_CROP;
  const big = square(4 * size), half = square(2 * size), plain = square(size);
  const [bigPen, halfPen, plainPen] = [context(big), context(half), context(plain, true)];
  bigPen.imageSmoothingQuality = "high";
  bigPen.drawImage(image, (image.naturalWidth - side) / 2, (image.naturalHeight - side) / 2, side, side, 0, 0, 4 * size, 4 * size);
  halfPen.imageSmoothingQuality = "high";
  halfPen.drawImage(big, 0, 0, 2 * size, 2 * size);
  plainPen.imageSmoothingQuality = "high";
  plainPen.filter = "contrast(1.2) saturate(1.3)";
  plainPen.drawImage(half, 0, 0, size, size);
  const palette = readable ? paletteOf(plainPen.getImageData(0, 0, size, size).data) : null;
  return { image, radius, size, big, plain, palette, frames: [] };
}

/**
 * Each cell with fewer than 2 of its 8 neighbours in its color takes the color most of them have; the cells of the
 * edge stay.
 * @param {Uint8Array} colors
 * @param {number} size
 */
function despeckle(colors, size) {
  const kept = colors.slice();
  for (let y = 1; y < size - 1; y++) for (let x = 1; x < size - 1; x++) {
    const at = y * size + x, around = [];
    for (let a = -1; a <= 1; a++) for (let b = -1; b <= 1; b++) if (a || b) around.push(colors[at + a * size + b]);
    if (around.filter((color) => color === colors[at]).length >= 2) continue;
    const count = new Uint8Array(PALETTE);
    let most = around[0];
    for (const color of around) if (++count[color] > count[most]) most = color;
    kept[at] = most;
  }
  return kept;
}

/**
 * The label with its palette, turned by `step` of the 64 steps of a turn: the big drawing of the cover turned and
 * brought to the size of the label with more contrast and saturation, each pixel in its nearest color of the palette,
 * the lone ones in the color around them, and the rim of the label in the mean color at 0.6.
 * @param {Label} label
 * @param {number[][]} palette
 * @param {number} step
 */
function frameOf({ big, size, radius }, palette, step) {
  const pen = context(square(size), true);
  pen.imageSmoothingQuality = "high";
  pen.filter = "contrast(1.35) saturate(1.3)";
  pen.translate(size / 2, size / 2);
  pen.rotate(step * 2 * Math.PI / TURN_STEPS);
  pen.drawImage(big, -size / 2, -size / 2, size, size);
  const image = pen.getImageData(0, 0, size, size), pixels = image.data, n = size * size, mean = [0, 0, 0];
  despeckle(Uint8Array.from({ length: n }, (_, i) => nearest(pixels, 4 * i, palette)), size).forEach((k, i) => {
    pixels.set([...palette[k], 255], 4 * i);
    for (let q = 0; q < 3; q++) mean[q] += palette[k][q];
  });
  const rim = mean.map((sum) => sum / n * 0.6);
  for (let y = 0; y < size; y++) for (let x = 0; x < size; x++) {
    const r = Math.hypot(x + 0.5 - size / 2, y + 0.5 - size / 2);
    if (r > radius - 1 && r <= radius) pixels.set(rim, 4 * (y * size + x));
  }
  return image;
}

/**
 * @param {HTMLElement} element
 * @param {DOMRect} D
 * @returns {Box}
 */
export function rel(element, D) {
  const r = boxOf(element);
  return { x0: Math.round((r.left - D.left) / 2), y0: Math.round((r.top - D.top) / 2), x1: Math.round((r.right - D.left) / 2), y1: Math.round((r.bottom - D.top) / 2) };
}

/**
 * The label of the state on the screen of the title, with its lamp: lit while the record plays, blinking while it
 * loads.
 * @param {Brush} brush
 * @param {string} text
 * @param {Box} screen
 * @param {string} status
 * @param {number} wall
 */
function stateLabel(brush, text, screen, status, wall) {
  const lit = status === "playing" || (status === "loading" && !(Math.floor(wall / BLINK_MS) % 2));
  const lx0 = screen.x0 + 3, w = Math.min(widthOf(text, false) + 17, screen.x1 - lx0), ly1 = screen.y0 + 1, ly0 = ly1 - 13;
  boxShadow(brush, lx0, ly0, lx0 + w, ly1, 1, 1, 2);
  box(brush, lx0, ly0, lx0 + w, ly1, CREAM.base, CREAM.light, CREAM.shade, 2);
  const led = lit ? [rgb(255, 190, 170), rgb(232, 46, 34), rgb(150, 20, 14)] : [rgb(196, 150, 140), rgb(128, 72, 62), rgb(90, 46, 40)];
  /** @type {Record<string, number>} */
  const tones = { "#": OUTLINE, l: led[0], c: led[1], s: led[2] };
  [".###.", "#lcc#", "#ccs#", "#css#", ".###."].forEach((row, j) => [...row].forEach((bit, i) => {
    if (bit !== ".") dot(brush, lx0 + 4 + i, ly0 + 4 + j, tones[bit]);
  }));
  write(brush, text, false, lx0 + 12, ly0 + 10, INK, { clip: { x0: lx0, y0: ly0, x1: lx0 + w - 3, y1: ly1 } });
}

/**
 * The tempo on the line under the title, as on the glass of v0.7.0: the word in a faded cream, the number in amber and
 * the speed in cyan, each 3 cells after the one before, in the regular face with the shadow of the letters, from the
 * left of the glass.
 * @param {Brush} brush
 * @param {string[]} texts the word, the number and the speed
 * @param {number} baseline
 * @param {Box} clip the glass, less 3 cells on each side
 */
function tempoLine(brush, texts, baseline, clip) {
  let pen = clip.x0;
  texts.forEach((text, i) => {
    write(brush, text, false, pen, baseline, TEMPO_TONES[i], { shadow: OUTLINE, clip, bold: false });
    pen += widthOf(text, false, false) + TEMPO_GAP;
  });
}

/**
 * The channel on the line under the title, as on the glass of v0.7.0: in the regular face, in a faded cream, with the
 * shadow of the letters, from the left of the glass. One wider than its room is cut with "...", at a space when the
 * cut falls inside a word and a space lies in its second half.
 * @param {Brush} brush
 * @param {string} text
 * @param {number} baseline
 * @param {Box} clip the glass, less 3 cells on each side
 * @param {number} room the cells the channel can take from the left of the clip
 */
function channelLine(brush, text, baseline, clip, room) {
  let cut = text;
  if (widthOf(cut, false, false) > room) {
    while (widthOf(cut + ELLIPSIS, false, false) > room) cut = cut.slice(0, -1);
    const space = cut.lastIndexOf(" ");
    if (!/\s/.test(text[cut.length]) && space > cut.length / 2) cut = cut.slice(0, space);
    cut = cut.trimEnd().replace(/[,.;:-]+$/, "") + ELLIPSIS;
  }
  write(brush, cut, false, clip.x0, baseline, CHANNEL_TONE, { shadow: OUTLINE, clip, bold: false });
}

/**
 * The angle of a cell of the ring of the save from noon, clockwise.
 * @param {number[]} cell
 */
function fromNoon([x, y]) {
  return (Math.atan2(x + 0.5 - SAVE_SIZE / 2, SAVE_SIZE / 2 - y - 0.5) + 2 * Math.PI) % (2 * Math.PI);
}

/**
 * The save of the deck on air at the end of the channel line, as v0.7.0 drew it on the glass: the ⊕ of the button in 9
 * cells, with the shadow of the letters. While the record downloads, the ring lights in amber clockwise and the plus
 * dims; once its download failed, the plus is red; once the record is on the shelf, an amber disc with a dark check.
 * The button stays over it, see through, with the click.
 * @param {Brush} brush
 * @param {HTMLElement} save
 * @param {number} x0
 * @param {number} y0
 */
function saveOnGlass(brush, save, x0, y0) {
  const saved = save.classList.contains("saved");
  const downloading = save.classList.contains("downloading");
  const lit = Math.round((SAVE_ROUND.length * parseFloat(save.style.getPropertyValue("--p"))) / 100);
  const plus = downloading ? rgb(110, 98, 84) : save.classList.contains("retry") ? rgb(242, 115, 94) : rgb(251, 239, 217);
  const ring = SAVE_ROUND.map(([x, y], i) => [x, y, saved ? AMBER[2] : i < lit ? AMBER[1] : CHANNEL_TONE]);
  const face = saved
    ? [...SAVE_INSIDE.map(([x, y]) => [x, y, AMBER[1]]), ...SAVE_CHECK.map(([x, y]) => [x, y, INK])]
    : SAVE_PLUS.map(([x, y]) => [x, y, plus]);
  const cells = [...ring, ...face];
  for (const [x, y] of cells) dot(brush, x0 + x, y0 + y + 1, OUTLINE);
  for (const [x, y, tone] of cells) dot(brush, x0 + x, y0 + y, tone);
}

/**
 * The screen of the title: the frame of 4 cells, the dark glass, and in it three lines, as on v0.7.0: the title, 10
 * cells under it its channel, with the save of the deck on air at its end, and 21 cells under it its tempo, the block
 * of 28 cells in the middle of the glass. A title wider than the glass scrolls, still 2 s at the start of each turn and
 * then 12 cells a second, its ends fading into the glass; with reduced motion it stays still.
 * @param {Brush} brush
 * @param {Box} screen
 * @param {string} title
 * @param {number} shift
 * @param {string} channel
 * @param {string[]} tempo the word, the number and the speed
 * @param {HTMLElement | null} save the save button, while it shows
 * @returns {boolean} whether the title scrolls
 */
function titleScreen(brush, screen, title, shift, channel, tempo, save) {
  const { x0, y0, x1, y1 } = screen;
  boxShadow(brush, x0, y0, x1, y1, 1, 2, 2);
  box(brush, x0, y0, x1, y1, rgb(112, 58, 32), rgb(168, 100, 62), rgb(62, 30, 15), 2);
  fill(brush, x0 + 2, y0 + 2, x1 - 2, y1 - 2, rgb(112, 58, 32));
  fill(brush, x0 + 2, y0 + 2, x1 - 2, y0 + 3, rgb(140, 78, 44));
  fill(brush, x0 + 2, y0 + 2, x0 + 3, y1 - 2, rgb(140, 78, 44));
  fill(brush, x0 + 3, y0 + 3, x1 - 3, y1 - 3, OUTLINE);
  const ix0 = x0 + 4, iy0 = y0 + 4, ix1 = x1 - 4, iy1 = y1 - 4;
  fill(brush, ix0, iy0, ix1, iy1, GLASS);
  fill(brush, ix0, iy0, ix1, iy0 + 1, rgb(10, 8, 6));
  fill(brush, ix0, iy0, ix0 + 1, iy1, rgb(14, 11, 9));
  const baseline = iy0 + Math.floor((iy1 - iy0 - GLASS_LINES) / 2) + 7;
  const clip = { x0: ix0 + 3, y0: iy0, x1: ix1 - 3, y1: iy1 }, bright = rgb(251, 239, 217);
  channelLine(brush, channel, baseline + CHANNEL_DOWN, clip, clip.x1 - clip.x0 - (save ? SAVE_SIZE + SAVE_GAP : 0));
  if (save) saveOnGlass(brush, save, clip.x1 - SAVE_SIZE, baseline + 2);
  tempoLine(brush, tempo, baseline + TEMPO_DOWN, clip);
  const scrolls = widthOf(title, false) > clip.x1 - clip.x0 && !reducedMotion.matches;
  if (!scrolls) {
    write(brush, title, false, clip.x0, baseline, bright, { shadow: OUTLINE, clip });
    return false;
  }
  write(brush, title + SEPARATOR + title + SEPARATOR, false, clip.x0 - shift, baseline, bright, { shadow: OUTLINE, clip });
  for (let y = Math.max(iy0 + 1, baseline - 10); y < Math.min(iy1, baseline + 3); y++) {
    for (const x of [clip.x0, clip.x1 - 1]) brush.cells[y * brush.width + x] = GLASS;
    for (const x of [clip.x0 + 1, clip.x1 - 2]) if ((x + y) % 2) brush.cells[y * brush.width + x] = GLASS;
  }
  return true;
}

/**
 * The times, one cell tighter than the face: each span takes the width of its text in cells, so the bar runs between
 * them as it is drawn.
 * @param {Brush} brush
 * @param {HTMLElement[]} times
 * @param {DOMRect} D
 */
function clock(brush, times, D) {
  times.forEach((time, i) => {
    const text = time.textContent?.trim() ?? "", w = widthOf(text, true) - 1;
    if (time.style.width !== `${2 * w}px`) Object.assign(time.style, { width: `${2 * w}px`, minWidth: `${2 * w}px`, flex: "none" });
    const R = rel(time, D);
    write(brush, text, true, i ? R.x1 - w : R.x0, Math.round((R.y0 + R.y1) / 2) + 4, INK);
  });
}

/**
 * The bar: the sunken track, the amber up to the thumb and the cream thumb.
 * @param {Brush} brush
 * @param {HTMLInputElement} bar
 * @param {DOMRect} D
 */
function track(brush, bar, D) {
  const R = rel(bar, D), cy = Math.round((R.y0 + R.y1) / 2), x0 = R.x0, x1 = R.x1 + 1;
  const length = Number(bar.max), f = length > 0 ? bar.valueAsNumber / length : 0;
  const pw = 9, xp = Math.round(x0 + f * (x1 - x0 - pw));
  box(brush, x0, cy - 3, x1, cy + 4, rgb(52, 37, 28), rgb(24, 16, 12), rgb(84, 62, 46));
  for (let x = x0 + 2; x < x1 - 1; x++) dot(brush, x, cy + 4, rgb(248, 243, 232));
  if (xp + 4 > x0 + 1) {
    fill(brush, x0 + 1, cy - 1, xp + 4, cy + 3, AMBER[1]);
    fill(brush, x0 + 1, cy - 1, xp + 4, cy, AMBER[0]);
    fill(brush, x0 + 1, cy + 2, xp + 4, cy + 3, AMBER[2]);
  }
  boxShadow(brush, xp, cy - 6, xp + pw, cy + 7, 1, 1);
  box(brush, xp, cy - 6, xp + pw, cy + 7, CREAM.base, CREAM.light, CREAM.shade);
  for (const x of [xp + 3, xp + 5]) fill(brush, x, cy - 3, x + 1, cy + 4, rgb(150, 132, 110));
  fill(brush, xp + 4, cy - 3, xp + 5, cy + 4, CREAM.light);
}

/**
 * The round key of play and pause: the rim in a ramp with the light of the top left, amber, or the matte brass of
 * v0.7.0 while the key is off, and the cream face, with its icon faded while off.
 * @param {Brush} brush
 * @param {Box} R
 * @param {boolean} down
 * @param {boolean} pausing
 * @param {boolean} off
 */
function roundKey(brush, R, down, pausing, off) {
  const cx = (R.x0 + R.x1) / 2, cy = (R.y0 + R.y1) / 2 + (down ? 1 : 0);
  const Rr = Math.min(18, Math.floor(Math.min(R.x1 - R.x0, R.y1 - R.y0) / 2) - 1);
  const face = sphere(rgb(243, 236, 222), rgb(255, 253, 248), rgb(208, 196, 176), Rr - 5, 1.6, 0.55);
  const [edge, lit, top, upper, lower, bottom] = off ? BRASS_RIM : AMBER_RIM;
  disc(brush, cx, cy, Rr, (dx, dy, r) => {
    if (r <= Rr - 5) return face(dx, dy, r);
    if (r <= Rr - 4) return OUTLINE;
    const c = -(dx + dy) / (r * Math.SQRT2);
    if (r > Rr - 1 && c < -0.3) return edge;
    if (r <= Rr - 3 && c > 0.62) return lit;
    return c > 0.5 ? top : c > -0.05 ? upper : c > -0.55 ? lower : bottom;
  }, down ? [0, 1] : [1, 2]);
  icon(brush, pausing ? "pause" : "play", cx + (pausing ? 0 : 1), cy, off ? rgb(140, 126, 108) : INK);
}

/**
 * A key of wood: the face, its bevel and its shadow, and the icon, cream, amber while it is on, and faded while it is
 * off.
 * @param {Brush} brush
 * @param {Box} R
 * @param {boolean} down
 * @param {HTMLButtonElement} key
 */
function woodKey(brush, R, down, key) {
  const { x0, x1, y1 } = R, y0 = R.y0 + (down ? 2 : 0);
  boxShadow(brush, x0, y0, x1, y1, 1, 2, 2);
  box(brush, x0, y0, x1, y1, rgb(124, 62, 33), rgb(196, 124, 78), rgb(92, 44, 22), 2);
  for (let x = x0 + 4; x < x1 - 4; x++) [y0 + 3, y1 - 4].forEach((y) => dot(brush, x, y, rgb(146, 76, 42)));
  for (let y = y0 + 4; y < y1 - 4; y++) [x0 + 3, x1 - 4].forEach((x) => dot(brush, x, y, rgb(146, 76, 42)));
  const on = key.getAttribute("aria-pressed") === "true";
  const color = key.disabled ? rgb(200, 156, 126) : on ? rgb(255, 206, 96) : rgb(247, 235, 214);
  icon(brush, /** @type {string} */ (key.classList.item(0)), (x0 + x1) / 2, (y0 + y1) / 2, color);
}

/**
 * The tonearm at the angle th: the counterweight, the tube of steady width with its light, its middle and its shade,
 * the ball on the pivot and the head bent 30 degrees to the spindle, with a hard shadow under it.
 * @param {Brush} brush
 * @param {Turntable} g
 * @param {number} th
 */
function arm(brush, g, th) {
  const { Px, Py, L, cx: pcx, cy: pcy, Rp } = g, dx = -Math.sin(th), dy = Math.cos(th), ex = Math.cos(th), ey = Math.sin(th);
  const vertical = Math.abs(dy) >= Math.abs(dx), rb = 5.5, cw1 = g.Rb + 1, cw0 = cw1 + 11, cwh = 4.5;
  const { H0x, H0y, hdx, hdy } = head(g, th), hex = hdy, hey = -hdx;
  const litS = -(Math.sign(hex + hey) || 1), outS = -(Math.sign((pcx - H0x) * hex + (pcy - H0y) * hey) || 1);
  /** @type {Record<string, number>} */
  const HK = { J: rgb(34, 30, 30), L: rgb(150, 153, 160), M: rgb(96, 98, 106), D: rgb(60, 62, 68), T: rgb(226, 218, 200), U: rgb(244, 238, 224) };
  const tipLit = hdx + hdy < 0;
  /**
   * @param {number} u
   * @param {number} v
   */
  const headPart = (u, v) => {
    if (v < 0 || v >= HEAD) return "";
    const ul = u * litS, uo = u * outS;
    if (v >= HEAD - 8 && v < HEAD - 6 && uo > 3.5 && uo <= 8.5) return (tipLit ? v < HEAD - 7 : v >= HEAD - 7) ? "U" : "T";
    if (Math.abs(u) > 3.5) return "";
    if (v < 1) return "J";
    if (ul > 2.5) return "L";
    if (v >= HEAD - 1) return tipLit ? "L" : "D";
    if (v < 2 && !tipLit) return "L";
    if (ul < -2.5) return "D";
    return "M";
  };
  /** @type {Record<string, number>} */
  const WK = { J: OUTLINE, P: rgb(70, 72, 78), X: rgb(42, 44, 50), B: rgb(176, 179, 186), b: rgb(140, 143, 150), L: rgb(140, 143, 150), S: rgb(56, 58, 64), D: rgb(76, 78, 84), M: rgb(92, 94, 100) };
  /**
   * @param {number} t
   * @param {number} s
   */
  const weightPart = (t, s) => {
    const rc = Math.abs(t) > cwh - 1 ? 1 : 0;
    if (s < -cw0 + rc || s > -cw1 || Math.abs(t) > cwh) return "";
    if (s > -cw1 - 1) return "J";
    if (s < -cw0 + 2 + rc) return "P";
    if (s < -cw0 + 3 + rc) return "X";
    if (Math.abs(s + (cw0 + cw1) / 2) < 0.5) return t < 0 ? "B" : "b";
    return t < -cwh + 1.5 ? "L" : t > cwh - 1.5 ? "S" : t > cwh - 3 ? "D" : "M";
  };
  /**
   * The part that covers most of the 64 points of a cell, when they cover half of it.
   * @param {number} x
   * @param {number} y
   * @param {number} ox
   * @param {number} oy
   * @param {(a: number, b: number) => string} part
   */
  const most = (x, y, ox, oy, part) => {
    /** @type {Record<string, number>} */
    const count = {};
    let best = "", top = 0, all = 0;
    for (let j = 0; j < 8; j++) for (let i = 0; i < 8; i++) {
      const found = part(x + (i + 0.5) / 8 - ox, y + (j + 0.5) / 8 - oy);
      if (!found) continue;
      all++;
      count[found] = (count[found] ?? 0) + 1;
      if (count[found] > top) [top, best] = [count[found], found];
    }
    return all >= 32 ? best : "";
  };
  const nT = Math.min(4, Math.max(3, Math.round(3.2 / Math.max(Math.abs(dx), Math.abs(dy))))), hT = nT / 2;
  const ext = 22, W = brush.width, H = brush.height;
  const x0 = Math.max(0, Math.floor(Math.min(Px, Px + dx * L, Px - dx * cw0) - ext)), x1 = Math.min(W - 1, Math.ceil(Math.max(Px, Px + dx * L, Px - dx * cw0) + ext));
  const y0 = Math.max(0, Math.floor(Math.min(Py, Py + dy * L, Py - dy * cw0) - ext)), y1 = Math.min(H - 1, Math.ceil(Math.max(Py, Py + dy * L, Py - dy * cw0) + ext));
  const bw = x1 - x0 + 1, parts = new Uint8Array(bw * (y1 - y0 + 1)), sides = new Int8Array(bw * (y1 - y0 + 1));
  /** @type {string[]} */
  const headAt = [];
  /** @type {string[]} */
  const weightAt = [];
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
    const qx = x + 0.5 - Px, qy = y + 0.5 - Py, s = qx * dx + qy * dy, t = qx * ex + qy * ey, i = (y - y0) * bw + (x - x0);
    let p = 0, side = 0;
    if (s >= -cw1 && s <= L - HEAD) {
      const q = vertical ? x + 0.5 - (Px + ((y + 0.5 - Py) * dx) / dy) : y + 0.5 - (Py + ((x + 0.5 - Px) * dy) / dx);
      if (q > -hT && q <= hT) [p, side] = [4, q <= -hT + 1 ? 1 : q > hT - 1 ? 3 : 2];
    }
    if (s >= -cw0 - 1 && s <= -cw1 + 1 && Math.abs(t) <= cwh + 1) {
      const found = most(x, y, Px, Py, (a, b) => weightPart(a * ex + b * ey, a * dx + b * dy));
      if (found) [p, weightAt[i]] = [5, found];
    }
    if (Math.abs(x + 0.5 - H0x) < 20 && Math.abs(y + 0.5 - H0y) < 20) {
      const found = most(x, y, H0x, H0y, (a, b) => headPart(a * hex + b * hey, a * hdx + b * hdy));
      if (found) [p, headAt[i]] = [2, found];
    }
    if (qx * qx + qy * qy <= rb * rb) p = 1;
    parts[i] = p;
    sides[i] = side;
  }
  /**
   * @param {number} x
   * @param {number} y
   */
  const at = (x, y) => (x < x0 || y < y0 || x > x1 || y > y1 ? 0 : parts[(y - y0) * bw + (x - x0)]);
  /**
   * @param {number} x
   * @param {number} y
   */
  const touches = (x, y) => at(x - 1, y) || at(x + 1, y) || at(x, y - 1) || at(x, y + 1);
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
    if (at(x, y) || touches(x, y)) continue;
    if (at(x - 1, y - 2) || at(x - 2, y - 2) || at(x - 2, y - 3) === 2) {
      const r = Math.hypot(x + 0.5 - pcx, y + 0.5 - pcy);
      dot(brush, x, y, r < g.Rr ? rgb(6, 5, 4) : r <= Rp + 1 ? rgb(0, 0, 0, 97) : SHADOW_SOFT);
    }
  }
  /** @type {Record<number, number[]>} */
  const TONES = {
    1: [rgb(234, 227, 212), rgb(255, 251, 242), rgb(160, 150, 134)],
    2: [rgb(150, 154, 162), rgb(212, 216, 224), rgb(92, 96, 104)],
    4: [rgb(226, 218, 200), rgb(250, 244, 230), rgb(168, 156, 136)],
    5: [rgb(92, 94, 100), rgb(140, 143, 150), rgb(56, 58, 64)],
  };
  for (let y = y0; y <= y1; y++) for (let x = x0; x <= x1; x++) {
    const p = at(x, y), i = (y - y0) * bw + (x - x0);
    if (!p) {
      if (touches(x, y)) dot(brush, x, y, OUTLINE);
      continue;
    }
    const [c, light, shade] = TONES[p];
    const qx = x + 0.5 - Px, qy = y + 0.5 - Py;
    let tone = c;
    if (p === 1) {
      const r = Math.hypot(qx, qy);
      tone = Math.hypot(qx + 2.2, qy + 2.2) < 1.4 ? light : (r > rb - 2.2 && qx + qy > 0.3 * r) || (qx + qy) / rb > 1 ? shade : c;
    } else if (p === 4) tone = sides[i] === 1 ? light : sides[i] === 3 ? shade : c;
    else if (p === 2) tone = HK[headAt[i]] ?? c;
    else if (p === 5) tone = WK[weightAt[i]] ?? c;
    dot(brush, x, y, tone);
  }
  for (let y = Math.floor(Py - rb - 1); y <= Math.ceil(Py + rb + 1); y++) for (let x = Math.floor(Px - rb - 1); x <= Math.ceil(Px + rb + 1); x++) {
    const r = Math.hypot(x + 0.5 - Px, y + 0.5 - Py);
    if (r > rb && r <= rb + 1 && at(x, y) !== 1) dot(brush, x, y, OUTLINE);
  }
}

/**
 * The head of the arm: it starts 16 cells before the end of the tube and bends 30 degrees to the spindle; its tip is
 * the needle.
 * @param {Turntable} g
 * @param {number} th
 */
function head(g, th) {
  const dx = -Math.sin(th), dy = Math.cos(th), wx = g.cx - (g.Px + dx * g.L), wy = g.cy - (g.Py + dy * g.L);
  const fi = (Math.sign(-dy * wx + dx * wy) || 1) * HEAD_BEND;
  return {
    H0x: g.Px + dx * (g.L - HEAD), H0y: g.Py + dy * (g.L - HEAD),
    hdx: dx * Math.cos(fi) - dy * Math.sin(fi), hdy: dx * Math.sin(fi) + dy * Math.cos(fi),
  };
}

/**
 * The angle of the arm whose needle is at the radius rho of the record: the arm turns from its rest to where the
 * needle comes nearest the spindle, and the needle goes in all the way.
 * @param {Turntable} g
 * @param {number} rho
 */
function angleFor(g, rho) {
  /** @param {number} th */
  const tip = (th) => {
    const h = head(g, th);
    return Math.hypot(h.H0x + HEAD * h.hdx - g.cx, h.H0y + HEAD * h.hdy - g.cy);
  };
  let nearest = 0, least = Infinity;
  for (let k = 0; k <= 160; k++) {
    const th = (k / 160) * 1.6, d = tip(th);
    if (d < least) [least, nearest] = [d, th];
  }
  let a = 0, b = nearest;
  for (let i = 0; i < 40; i++) {
    const m = (a + b) / 2;
    if (tip(m) > rho) a = m;
    else b = m;
  }
  return (a + b) / 2;
}

/**
 * A timing curve of CSS, cubic-bezier(x1, y1, x2, y2), at the share t of its time.
 * @param {number[]} curve
 * @param {number} t
 */
function eased([x1, y1, x2, y2], t) {
  /**
   * @param {number} a
   * @param {number} b
   * @param {number} s
   */
  const at = (a, b, s) => 3 * a * s * (1 - s) ** 2 + 3 * b * s * s * (1 - s) + s ** 3;
  let lo = 0, hi = 1;
  for (let i = 0; i < 24; i++) {
    const mid = (lo + hi) / 2;
    if (at(x1, x2, mid) < t) lo = mid;
    else hi = mid;
  }
  return at(y1, y2, (lo + hi) / 2);
}

/**
 * The lid over the parts, 5 by 4, as high as the room above the label of the state, in the middle of the deck.
 * @param {number} statusY0 the top of the label of the state, in cells
 * @param {number} W
 * @returns {Box}
 */
function lidAbove(statusY0, W) {
  const y1 = statusY0 - LID_GAP, width = (y1 - LID_TOP) * 1.25, x0 = Math.round((W - CASE_SHADOW - width) / 2);
  return { x0, y0: LID_TOP, x1: Math.round(x0 + width), y1 };
}

/**
 * The lid left of the parts, as the DJ desk of v0.7.0 laid its turntables: in the thinner case of that desk, 2 cells
 * inside its plate and 4 cells from the parts, 5 by 4, as wide as the room left of the label of the state, in the
 * middle of the height.
 * @param {number} statusX0 the left of the label of the state, in cells
 * @param {number} H
 * @returns {Box}
 */
function lidBeside(statusX0, H) {
  const width = statusX0 - LID_GAP_BESIDE - LID_LEFT_BESIDE, y0 = Math.round((H - CASE_SHADOW - width / 1.25) / 2);
  return { x0: LID_LEFT_BESIDE, y0, x1: LID_LEFT_BESIDE + width, y1: Math.round(y0 + width / 1.25) };
}

/**
 * @param {HTMLElement} root
 * @param {() => Shown | undefined} shown
 * @returns {() => void}
 */
export function dress(root, shown) {
  const desk = Boolean(root.closest(".desk"));
  const host = desk ? root : Object.assign(document.createElement("div"), { className: "lid" });
  /** @param {string} name */
  const part = (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`));
  /** @type {Parts} */
  const parts = {
    status: part("status"), title: part("title"), channel: part("channel > span"), tempo: part("tempo"),
    times: [part("elapsed"), part("length")], bar: /** @type {HTMLInputElement} */ (part("bar")),
    keys: [.../** @type {NodeListOf<HTMLButtonElement>} */ (root.querySelectorAll(".buttons button"))],
  };
  const side = part("side");
  const buttons = part("buttons");
  let shiftX = 0;
  let shiftY = 0;
  let cached = "";
  /** @type {Uint32Array<ArrayBuffer>} */
  let base = new Uint32Array(0);
  /** @type {Uint32Array<ArrayBuffer>} */
  let bare = new Uint32Array(0);
  let named = "";
  let since = 0;
  let ticker = 0;
  let tickFrame = 0;
  let pace = 0;
  let turns = 0;
  let turnStart = -1;
  let step = -1;
  let spinning = 0;
  let seen = desk;
  let settle = true;
  let framed = 0;
  let arrival = { since: -Infinity, coming: false };
  let swing = { from: 0, to: 0, since: -Infinity };
  let spared = ["", ""];
  const inSight = () => seen && (desk || !document.hidden);
  /** @type {Cover} */
  let cover = { src: "", image: null, readable: false };
  /** @type {Label | null} */
  let label = null;
  let center = [0, 0];
  const labelCanvas = Object.assign(document.createElement("canvas"), { hidden: true });
  labelCanvas.setAttribute("aria-hidden", "true");
  labelCanvas.style.cssText = LABEL_CANVAS;
  const printedPlate = Object.assign(document.createElement("span"), { className: "nameplate", hidden: true });
  printedPlate.setAttribute("aria-hidden", "true");
  printedPlate.append(...NAMEPLATE.map((line, i) => Object.assign(document.createElement(i ? "span" : "b"), { textContent: line })));

  /**
   * Shows the printed nameplate with its right edge on the column `right` and its foot on the row `foot` of the canvas,
   * its letters 2.4 % of the width of the turntable and 10 px at most, as v0.7.0 sized them, and gives the cells it
   * takes with the ring of its mold.
   * @param {number} width the turntable, in cells
   * @param {number} right
   * @param {number} foot
   * @returns {Box}
   */
  function printPlate(width, right, foot) {
    printedPlate.hidden = false;
    printedPlate.style.fontSize = `${Math.min(width * CELL * LETTERING_SIZE, LETTERING_MOST)}px`;
    const { width: w, height: h } = boxOf(printedPlate);
    Object.assign(printedPlate.style, { left: `${right * CELL - w}px`, top: `${foot * CELL - h}px` });
    return { x0: right - Math.ceil(w / CELL) - 1, y0: foot - Math.ceil(h / CELL) - 1, x1: right + 1, y1: foot + 1 };
  }

  /**
   * Loads the cover as a picture whose pixels can be read, then as a plain picture, then as `spare`, each when the one
   * before fails.
   * @param {string} src
   * @param {string} spare
   */
  function load(src, spare) {
    cover = { src, image: null, readable: false };
    /** @param {[string, boolean][]} tries */
    const take = ([[url, readable], ...rest]) => {
      const image = Object.assign(new Image(), { crossOrigin: readable ? "anonymous" : null, referrerPolicy: "no-referrer" });
      image.addEventListener("load", () => {
        if (cover.src !== src) return;
        cover = { src, image, readable };
        redraw();
      });
      image.addEventListener("error", () => { if (cover.src === src && rest.length) take(rest); });
      image.src = url;
    };
    /** @type {[string, boolean][]} */
    const tries = [[src, true], [src, false]];
    if (spare && src !== spare) tries.push([spare, true]);
    if (src) take(tries);
  }

  /**
   * On the stage, the picture of the cover of a track with no picture of its own, or whose picture fails, as v0.7.0
   * drew it; on the desk, none, and the label stays plain wine, as the desk of v0.7.0 left it.
   * @param {Shown["track"] | undefined} track
   */
  function spareOf(track) {
    if (desk || !track) return "";
    const { ref = "", title = "" } = track, key = `${ref}\n${title}`;
    if (spared[0] !== key) spared = [key, lettered(ref, title)];
    return spared[1];
  }

  /** @param {number} now */
  const turnsAt = (now) => turnStart < 0 ? turns : turns + (now - turnStart) / TURN_MS;

  /**
   * Starts the turn of the label while the deck plays or loads, and stops it where it is when the deck does neither or
   * the motion is reduced.
   * @param {number} now
   */
  function steer(now) {
    const on = TURNING.includes(shown()?.status ?? "idle") && !reducedMotion.matches;
    if (on !== turnStart >= 0) [turns, turnStart] = [turnsAt(now), on ? now : -1];
  }

  /**
   * Paints the canvas of the cover when the turn reaches another of its 64 steps, or when `step` is reset (new label,
   * visibility return, or context restoration): with the palette, the frame of that step; without it, the label turned
   * as a whole, cell by cell.
   * @param {number} now
   */
  function show(now) {
    if (!label || document.hidden || !seen) return;
    const at = Math.round(turnsAt(now) * TURN_STEPS) % TURN_STEPS;
    if (at === step || !labelCanvas.checkVisibility()) return;
    step = at;
    const pen = context(labelCanvas);
    if (label.palette) {
      label.frames[at] ??= frameOf(label, label.palette, at);
      pen.putImageData(label.frames[at], 0, 0);
      return;
    }
    pen.imageSmoothingEnabled = false;
    pen.clearRect(0, 0, label.size, label.size);
    pen.translate(center[0], center[1]);
    pen.rotate(at * 2 * Math.PI / TURN_STEPS);
    pen.drawImage(label.plain, -label.size / 2, -label.size / 2);
    pen.setTransform(1, 0, 0, 1, 0, 0);
  }

  function spin() {
    const now = performance.now();
    spinning = turnStart >= 0 && label && seen ? requestAnimationFrame(spin) : 0;
    show(now);
  }

  /**
   * The cover on its canvas over the label of the record of g, and its turn; the cells of g are `zoom` cells of the
   * canvas of the engine.
   * @param {Turntable | null} g
   * @param {number} zoom
   * @returns {Box | null} the canvas of the cover, in cells of the turntable
   */
  function turnLabel(g, zoom) {
    const track = shown()?.track, spare = spareOf(track), src = track?.thumb || spare;
    if (src !== cover.src) load(src, spare);
    const prev = label;
    /** @type {Box | null} */
    let hole = null;
    if (g?.record && cover.image) {
      if (label?.image !== cover.image || label.radius !== g.Ri) label = labelOf(cover.image, cover.readable, g.Ri);
      const { size } = label, x0 = Math.round(g.cx - size / 2), y0 = Math.round(g.cy - size / 2), px = zoom * CELL;
      [hole, center] = [{ x0, y0, x1: x0 + size, y1: y0 + size }, [g.cx - x0, g.cy - y0]];
      if (labelCanvas.width !== size) Object.assign(labelCanvas, { width: size, height: size });
      const left = `${x0 * px}px`, top = `${y0 * px}px`, dim = `${size * px}px`;
      if (labelCanvas.style.left !== left || labelCanvas.style.top !== top || labelCanvas.style.width !== dim) {
        Object.assign(labelCanvas.style, { left, top, width: dim, height: dim });
      }
    } else label = null;
    labelCanvas.hidden = !label;
    if (label !== prev) step = -1;
    const now = performance.now();
    steer(now);
    if (step < 0) show(now);
    if (turnStart >= 0 && label && !spinning) spinning = requestAnimationFrame(spin);
    return hole;
  }

  /**
   * The angle of the arm of g from its rest, where its needle sits for the time of the bar.
   * @param {Turntable} g
   */
  function aim(g) {
    const reach = needle(shown(), parts.bar.valueAsNumber);
    return reach === null ? 0 : angleFor(g, reach * (g.Rr - 3));
  }

  /**
   * The angle the arm of the stage shows at `now`: on its way to the last angle it took, in 1 s, as the arm of v0.7.0
   * slid. A step of less than a cell at the needle, as the time of a playing track, moves only the end of the slide, as
   * v0.7.0 started its slide again only on a step of 0.1 degree; once the slide is over, it draws at once.
   * @param {Turntable} g
   * @param {number} now
   */
  function swung(g, now) {
    /** @param {number} t */
    const at = (t) => t >= 1 ? swing.to : swing.from + (swing.to - swing.from) * eased(SWING, t);
    const to = aim(g), was = at((now - swing.since) / SWING_MS);
    if (settle || reducedMotion.matches) swing = { from: to, to, since: -Infinity };
    else if (Math.abs(to - swing.to) * g.L >= 1) swing = { from: was, to, since: now };
    else swing = { ...swing, to };
    return at((now - swing.since) / SWING_MS);
  }

  function snap() {
    const r = boxOf(root), posX = r.left + scrollX, posY = r.top + scrollY;
    const axis = (/** @type {number} */ pos, /** @type {number} */ shift) => (
      Math.abs(Math.round(pos / CELL) * CELL - pos) < SNAP_EPS ? shift : Math.round((pos - shift) / CELL) * CELL - (pos - shift)
    );
    const nx = axis(posX, shiftX), ny = axis(posY, shiftY);
    if (nx === shiftX && ny === shiftY) return;
    [shiftX, shiftY] = [nx, ny];
    root.style.translate = `${nx}px ${ny}px`;
  }

  function clearTick() {
    clearTimeout(ticker);
    cancelAnimationFrame(tickFrame);
    ticker = 0;
    tickFrame = 0;
  }

  function tick() {
    tickFrame = 0;
    redraw();
  }

  /**
   * @param {number} every
   * @param {number} left
   */
  function schedule(every, left) {
    if (!every || document.hidden) {
      clearTick();
      pace = every;
      return;
    }
    if (every === pace && (ticker || tickFrame)) return;
    clearTick();
    pace = every;
    ticker = setTimeout(() => {
      ticker = 0;
      tickFrame = requestAnimationFrame(tick);
    }, Math.ceil(left));
  }

  /** @param {Brush} brush */
  function sheet(brush) {
    snap();
    const errorHeight = /** @type {HTMLElement} */ (root.querySelector(".error")).offsetHeight;
    root.style.setProperty("--error-room", `${errorHeight && errorHeight + 4}px`);
    const D = boxOf(root), W = brush.width, H = brush.height;
    const deck = shown(), status = root.dataset.status ?? "idle";
    const statusBox = rel(parts.status, D);
    const beside = statusBox.x0 > (W - CASE_SHADOW) / 2, rim = beside ? CASE_BESIDE : CASE;
    const lid = beside ? lidBeside(statusBox.x0, H) : lidAbove(statusBox.y0, W);
    const lidH = lid.y1 - lid.y0, lidW = lidH * 1.25;
    const zoom = Math.max(1, Math.round(lidW / 100 / UNIT_MOST));
    const lidZoomed = { x0: lid.x0 / zoom, y0: lid.y0 / zoom, x1: lid.x1 / zoom, y1: lid.y1 / zoom };
    const g = lidH >= LID_LEAST ? turntableOf(lidZoomed, Boolean(deck?.track)) : null;
    const box = turnLabel(g, zoom);
    const keys = parts.keys.filter((key) => key.checkVisibility());
    const ends = keys.length ? [keys[0], keys[keys.length - 1]].map((key) => rel(key, D)) : [];
    const corners = beside || (ends.length > 0 && ends[0].x0 > rim + 21 && ends[1].x1 < W - CASE_SHADOW - rim - 12);
    root.toggleAttribute("data-corners", !beside && corners);
    const letter = side.checkVisibility() ? side.textContent ?? "" : "";
    const screen = { ...rel(parts.title, D), y1: rel(parts.tempo, D).y1 };
    const plateFoot = rel(buttons, D).y1 + NAMEPLATE_GAP + NAMEPLATE_HIGH;
    const plate = g && letter && !errorHeight && plateFoot + NAMEPLATE_SHADOW <= H - CASE_SHADOW - rim
      ? { ...screen, y1: plateFoot }
      : null;
    const printed = g && !letter ? printPlate(Math.min(W, lid.x1 - lid.x0 + LID_ROOM), W - CASE_SHADOW - rim - LETTERING_GAP, lid.y1) : null;
    if (!printed) printedPlate.hidden = true;
    const layout = [W, H, rim, lid.x0, lid.y0, lid.x1, lid.y1, g?.record, corners, Boolean(box), letter, plate?.x0, plate?.x1, plate?.y1, printed?.x0, printed?.y0].join();
    if (layout !== cached) [cached, base] = [layout, still(W, H, g, zoom, corners, box, letter, plate, printed, rim)];
    brush.cells.set(base);
    const written = parts.title.querySelector(".marquee > span")?.textContent ?? "";
    const title = SHORT.get(written) ?? written;
    const now = performance.now();
    if (title !== named) [named, since] = [title, now];
    const turn = widthOf(title + SEPARATOR, false);
    const inTurn = ((now - since) / 1000) % (SCROLL_PAUSE_S + turn / SCROLL_CELLS_S);
    const shift = inTurn < SCROLL_PAUSE_S ? 0 : Math.floor((inTurn - SCROLL_PAUSE_S) * SCROLL_CELLS_S) % turn;
    const channel = parts.channel.textContent?.trim() ?? "";
    const tempo = [...parts.tempo.children].map((each) => each.textContent ?? "");
    const save = /** @type {HTMLElement | null} */ (root.querySelector(".save:not([hidden])"));
    const scrolls = titleScreen(brush, screen, title, shift, SHORT.get(channel) ?? channel, tempo, save);
    const wall = Date.now();
    stateLabel(brush, (parts.status.textContent ?? "").trim().toUpperCase(), screen, status, wall);
    clock(brush, parts.times, D);
    track(brush, parts.bar, D);
    const pausing = root.hasAttribute("data-pausing");
    for (const key of keys) {
      const R = rel(key, D), down = !key.disabled && key.matches(":active, .down");
      if (key.classList.contains("toggle")) roundKey(brush, R, down, pausing, key.disabled);
      else woodKey(brush, R, down, key);
    }
    if (g) zoomed(brush, zoom, (big) => arm(big, g, aim(g)));
    const every = scrolls ? SCROLL_MS : status === "loading" ? BLINK_MS : 0;
    schedule(every, every ? every - ((scrolls ? now - since : wall) % every) : 0);
  }

  /**
   * The turntable alone, on the lid of the phone, while the lid is in sight: the case fills the lid, and the turntable
   * fills its plate but for 4 cells above and under it. The record comes in and leaves from clear and from .94 of its
   * size, and the arm slides, as on the stage of v0.7.0; both stand at once with reduced motion, and on the first paint
   * after the lid comes into sight.
   * @param {Brush} brush
   */
  function turntable(brush) {
    if (!inSight()) return;
    const W = brush.width, H = brush.height, lidY1 = H - CASE_SHADOW - LID_TOP, now = performance.now();
    const lidW = (lidY1 - LID_TOP) * 1.25, lidX0 = Math.round((W - CASE_SHADOW - lidW) / 2);
    const lid = { x0: lidX0, y0: LID_TOP, x1: lidX0 + lidW, y1: lidY1 };
    const g = turntableOf(lid, Boolean(shown()?.track)), edge = CASE_SHADOW + CASE + LETTERING_GAP;
    const printed = printPlate(W, W - edge, H - edge);
    const hole = turnLabel(g, 1), layout = [W, H, Boolean(hole), printed.x0, printed.y0].join();
    if (layout !== cached) {
      cached = layout;
      [bare, base] = [
        still(W, H, turntableOf(lid, false), 1, true, null, "", null, printed, CASE),
        still(W, H, turntableOf(lid, true), 1, true, hole, "", null, printed, CASE),
      ];
    }
    if (settle || reducedMotion.matches) arrival = { since: -Infinity, coming: g.record };
    else if (g.record !== arrival.coming) arrival = { since: now, coming: g.record };
    const t = now - arrival.since, clear = eased(CLEAR, Math.min(1, t / CLEAR_MS)), grown = eased(GROW, Math.min(1, t / GROW_MS));
    if (t >= GROW_MS) brush.cells.set(arrival.coming ? base : bare);
    else if (arrival.coming) arriving(brush, bare, base, g, clear, GROWN_FROM + (1 - GROWN_FROM) * grown);
    else arriving(brush, bare, base, g, 1 - clear, 1 - (1 - GROWN_FROM) * grown);
    arm(brush, g, swung(g, now));
    settle = false;
    if (framed || (t >= GROW_MS && now - swing.since >= SWING_MS)) return;
    framed = requestAnimationFrame(() => {
      framed = 0;
      redraw();
    });
  }

  function redraw() {
    if (inSight()) paint(host, desk ? sheet : turntable);
  }

  const watcher = new MutationObserver(redraw);
  for (const child of root.children) watcher.observe(child, { subtree: true, childList: true, characterData: true });
  host.prepend(labelCanvas);
  labelCanvas.after(printedPlate);
  labelCanvas.addEventListener("contextrestored", () => {
    step = -1;
    show(performance.now());
  });
  if (!desk) {
    host.setAttribute("aria-hidden", "true");
    root.prepend(host);
    const again = () => {
      settle = true;
      step = -1;
      redraw();
    };
    new IntersectionObserver((entries) => {
      seen = entries[entries.length - 1].isIntersecting;
      again();
    }).observe(host);
    document.addEventListener("visibilitychange", again);
    return redraw;
  }
  root.addEventListener("pointerdown", () => requestAnimationFrame(redraw));
  for (const type of ["pointerup", "pointercancel"]) document.addEventListener(type, () => requestAnimationFrame(redraw));
  new MutationObserver(redraw).observe(part("buttons"), { subtree: true, attributeFilter: ["class"] });
  document.addEventListener("visibilitychange", () => {
    clearTick();
    if (!document.hidden) {
      step = -1;
      show(performance.now());
      if (pace) tickFrame = requestAnimationFrame(tick);
    }
  });
  document.fonts.load(GRID.font).then(() => {
    gridReady = true;
    redraw();
  });
  return redraw;
}
