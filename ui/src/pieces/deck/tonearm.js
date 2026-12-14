/**
 * The tonearm: where its needle sits for the deck of the mirror.
 * With no record, or with the record stopped or at its end, the arm is on its rest: null.
 * Else the needle is on the record, as a share of its radius: on the edge, 0.95, when the track starts, and in a
 * straight line to the last groove, 0.4, when it ends.
 */

/** @typedef {{track: {duration: number | null, thumb: string | null, ref?: string, title?: string} | null, status: string}} Shown */

const EDGE = 0.95;
const LAST_GROOVE = 0.4;
const RESTING = ["idle", "ended"];

/**
 * @param {Shown | undefined} deck
 * @param {number} seconds
 */
export function needle(deck, seconds) {
  if (!deck?.track || RESTING.includes(deck.status)) return null;
  const length = deck.track.duration ?? 0;
  const played = length ? seconds / length : 0;
  return EDGE - played * (EDGE - LAST_GROOVE);
}
