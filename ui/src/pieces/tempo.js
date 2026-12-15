/** @import { LibraryRecord, PlaybackTrack, QueueEntry } from "../contract.js" */
/** @import { Tools } from "../main.js" */

const SAME_SPEED = 0.0005;

/**
 * A number to a tenth in the language the page has at the call: the texts set that language once they load, and this
 * module can load before them.
 * @param {number} value
 */
function decimal(value) {
  return value.toLocaleString(document.documentElement.lang, { minimumFractionDigits: 1, maximumFractionDigits: 1 });
}

/**
 * A tempo to a tenth in the language of the page, or dashes in place of the digits for none.
 * @param {number | null} bpm
 */
export function bpmText(bpm) {
  return bpm ? decimal(bpm) : decimal(10).replace(/\d/g, "-");
}

/**
 * How far a deck plays from the speed of its track: the sign and the percent to a tenth, or nothing under 0.05 %.
 * @param {number} shift the speed minus 1
 */
export function speedText(shift) {
  return Math.abs(shift) < SAME_SPEED ? "" : `${shift > 0 ? "+" : "-"}${decimal(Math.abs(shift * 100))}%`;
}

/**
 * The tempo of an entry of the queue, of the track on the deck or of a record of the shelf, as the app sends it with
 * each: the start, else the end, to a tenth.
 * @param {QueueEntry | PlaybackTrack | LibraryRecord | null | undefined} track
 */
export function tempoOf(track) {
  const bpm = track?.tempo?.start ?? track?.tempo?.end;
  return bpm ? Math.round(bpm * 10) / 10 : null;
}

/**
 * The tempo of the track on the deck, or of a record of the shelf, as the player writes it beside the artist: the text
 * of `player.bpm` with the tempo of `bpmText`, or nothing when none is known.
 * @param {PlaybackTrack | LibraryRecord | null | undefined} track
 * @param {Tools["t"]} t
 */
export function tempoText(track, t) {
  const bpm = tempoOf(track);
  return bpm ? t("player.bpm", { bpm: bpmText(bpm) }) : "";
}
