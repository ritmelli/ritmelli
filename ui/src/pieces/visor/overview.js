import { STEP_S, loudestOf } from "./waves.js";

/** @import { EffectsGrid } from "../../contract.js" */
/** @import { Wave } from "./waves.js" */
/**
 * @typedef {{hero: HTMLElement, slot: HTMLElement, screen: HTMLElement, refresh: () => void,
 *   span: number, width: number, tall: number, thickness: number, lit: string, dim: string, levels: number[]}} Summary
 */
/**
 * @typedef {{width: number, height: number, elapsed: number, seconds: number, dragging: boolean, columnPx: number,
 *   barPx: number, room: number, shift: number, first: number, finish: number, needle: number}} Frame
 */

export const ZOOM_S = 2.25;
export const PIN_W_PX = 3;
export const PIN_H_PX = 3.5;
export const CAP_W_PX = 8;

/**
 * @param {number} seconds
 * @param {number} span
 * @param {number} count
 */
export function playedAt(seconds, span, count) {
  return span && Math.ceil(seconds / span * count);
}

/** @param {number} phase */
function ease(phase) {
  const t = Math.min(1, Math.max(0, phase));
  return t * t * (3 - 2 * t);
}

/**
 * @param {number} a
 * @param {number} b
 * @param {number} t
 */
const mix = (a, b, t) => a + (b - a) * t;

/**
 * Average the part of each sample inside a widening column. Fractional edges keep quiet attacks from
 * flickering as the view moves. Stop at the last sample received for a stream.
 * @param {Wave | null} wave
 * @param {number} second
 * @param {number} span
 */
function bands(wave, second, span) {
  if (!wave) return [0, 0, 0];
  const from = Math.max(0, second / STEP_S);
  const to = Math.min(wave.count, (second + span) / STEP_S);
  let low = 0, mid = 0, high = 0;
  const { height, bytes } = wave;
  for (let i = Math.floor(from); i < to; i++) {
    const weight = (Math.min(to, i + 1) - Math.max(from, i)) / (to - from);
    low += height[loudestOf(bytes, i)] * weight;
    mid += height[bytes[3 * i + 1]] * weight;
    high += height[bytes[3 * i + 2]] * weight;
  }
  return [low, mid, high];
}

/**
 * Pull back from the live columns to the exact heights the desk has ready underneath. The point under
 * the needle always reads the current second. Hand the same scale to the visor for clicks and drags.
 * @param {CanvasRenderingContext2D} brush
 * @param {Summary} summary
 * @param {Wave | null} wave
 * @param {string[][]} colors
 * @param {Frame} frame
 * @param {EffectsGrid | null} grid
 */
export function overview(brush, summary, wave, colors, frame, grid) {
  const { slot, screen, span, tall, thickness, levels } = summary;
  const { width, height, elapsed, seconds, columnPx, barPx, room, shift, first, needle } = frame;
  // A drag previews its destination on the full track, even when the destination precedes the zoom.
  const joined = 0.94;
  const phase = !frame.dragging ? elapsed / ZOOM_S : joined;
  const zoom = ease(phase), fold = ease((phase - 0.16) / 0.79);
  const gather = ease((phase - 0.12) / 0.68), merge = ease((phase - 0.64) / 0.30);
  const cursor = mix(width * seconds / span, needle, (1 - zoom) ** 1.7);
  const left = first * (1 - zoom);
  const step = !frame.dragging ? (seconds - left) / cursor : span / width;
  const axis = Math.round(height / 2), baseline = mix(axis, tall, fold);
  const count = Math.ceil(width / columnPx);
  const offset = shift * (1 - ease(phase / 0.18));
  const settle = ease((phase - 0.43) / 0.51);
  const played = playedAt(seconds, span, levels.length);
  const centerOf = (/** @type {number} */ j) => thickness / 2 + (width - thickness) * j / Math.max(1, levels.length - 1);
  brush.save();
  for (let j = 0; j < levels.length; j++) {
    const start = Math.floor(j * count / levels.length);
    const end = Math.floor((j + 1) * count / levels.length);
    const middle = Math.floor((start + end) / 2);
    const target = centerOf(j);
    for (let i = start; i < end; i++) {
      const main = i === middle;
      if (!main && gather === 1) continue;
      const x = i * columnPx - offset;
      const center = mix(x + barPx / 2, target, gather);
      const size = mix(barPx, thickness, gather);
      const from = mix(x + barPx / 2, start * columnPx, gather);
      const range = mix(1, end - start, gather) * columnPx;
      const [low, mid, high] = bands(wave, left + from * step, range * step);
      const top = mix(low * (axis - room), levels[j] * tall, settle);
      const alpha = main ? 1 : 1 - gather;
      const tones = colors[center < cursor ? 1 : 0];
      brush.globalAlpha = alpha * (1 - fold);
      for (const [band, value] of [top, mid * (axis - room), high * (axis - room)].entries()) {
        brush.fillStyle = tones[band];
        brush.fillRect(center - size / 2, baseline - value, size, value * (2 - fold));
      }
      brush.globalAlpha = alpha * fold;
      brush.fillStyle = j < played ? summary.lit : summary.dim;
      brush.fillRect(center - size / 2, baseline - top, size, top * (2 - fold));
    }
  }
  brush.globalAlpha = (1 - fold) * 0.22;
  brush.fillStyle = "white";
  brush.fillRect(0, baseline, width, 1);
  if (grid && gather < 1) {
    const n = Math.ceil((Math.max(left, grid.start) - grid.phase) / grid.period);
    const end = Math.min(grid.end, left + width * step);
    for (let beat = grid.phase + n * grid.period; beat <= end; beat += grid.period) {
      const x = (beat - left) / step;
      brush.fillStyle = colors[x < cursor ? 1 : 0][2];
      brush.globalAlpha = (1 - gather) * 0.3;
      brush.fillRect(x, 0, 1, height);
      brush.globalAlpha = 1 - gather;
      for (const y of [0, height - PIN_H_PX]) brush.fillRect(x - 1, y, PIN_W_PX, PIN_H_PX);
    }
  }
  brush.restore();

  // Aim at the bar lit when the zoom ends, so crossing into it mid-zoom cannot make the needle jump.
  const index = Math.min(levels.length - 1, Math.max(0, playedAt(frame.dragging ? seconds : frame.finish, span, levels.length) - 1));
  // A drag can land beyond the last samples of a stream.
  const size = Math.max(levels[index] * tall, frame.dragging ? 2 * PIN_H_PX : 0);
  const x = mix(cursor, centerOf(index), merge), y = (tall - size) * merge;
  const reveal = ease((phase - joined) / (1 - joined));
  screen.style.setProperty("--pin-place", `translate(${x}px, ${y}px) scaleY(${mix(1, size / height, merge)})`);
  const pin = mix(CAP_W_PX, thickness, merge);
  screen.style.setProperty("--pin-width", `${pin}px`);
  screen.style.setProperty("--pin-glow", String(1 - merge));
  screen.style.setProperty("--pin", String(1 - reveal));
  slot.style.setProperty("--overview", String(reveal));
  // The needle holds the current time. Elsewhere the click follows the bars as they settle.
  const secondAt = (/** @type {number} */ pixel) => {
    if (Math.abs(pixel - x) <= pin / 2) return seconds;
    const time = mix(left + pixel * step, pixel * span / width, merge);
    return pixel < x ? Math.min(seconds, time) : Math.max(seconds, time);
  };
  return { secondAt, step: mix(step, span / width, merge) };
}
