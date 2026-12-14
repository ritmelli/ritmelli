/** @import { State } from "../contract.js" */

/**
 * What a play or pause button sends: a pause while a quick sound plays, which silences it and leaves a stopped deck
 * stopped, else a toggle. A toggle of a deck that plays or loads pauses it as a pause does.
 * @param {State["playback"]} playback
 */
export function playKey(playback) {
  return playback?.on_top.length ? "pause" : "toggle";
}
