/** @import { PlaybackTrack, QueueEntry } from "../contract.js" */
/** @import { Tools } from "../main.js" */

const SAME_SPEED = 0.0005;
const decimal = new Intl.NumberFormat(document.documentElement.lang, {
  minimumFractionDigits: 1,
  maximumFractionDigits: 1,
});
const NO_BPM = decimal.format(10).replace(/\d/g, "-");

/**
 * A tempo as the deck and the hero write it: to a tenth in the language of the page, or dashes in place of the digits
 * for none.
 * @param {number | null} bpm
 */
export function bpmText(bpm) {
  return bpm ? decimal.format(bpm) : NO_BPM;
}

/**
 * How far a deck plays from the speed of its track, as the deck and the hero write it: the sign and the percent to a
 * tenth, or nothing under 0.05 %.
 * @param {number} shift the speed minus 1
 */
export function speedText(shift) {
  return Math.abs(shift) < SAME_SPEED ? "" : `${shift > 0 ? "+" : "-"}${decimal.format(Math.abs(shift * 100))}%`;
}

/**
 * The tempo of an entry of the queue or of the track on the deck, as the app sends it with each: the start, else the
 * end, to a tenth.
 * @param {QueueEntry | PlaybackTrack | null | undefined} track
 */
export function tempoOf(track) {
  const bpm = track?.tempo?.start ?? track?.tempo?.end;
  return bpm ? Math.round(bpm * 10) / 10 : null;
}

/**
 * The tempo of the track on the deck as the player writes it beside the artist: the text of `player.bpm` with the tempo
 * of `bpmText`, or nothing when none is known.
 * @param {PlaybackTrack | null | undefined} track
 * @param {Tools["t"]} t
 */
export function tempoText(track, t) {
  const bpm = tempoOf(track);
  return bpm ? t("player.bpm", { bpm: bpmText(bpm) }) : "";
}
