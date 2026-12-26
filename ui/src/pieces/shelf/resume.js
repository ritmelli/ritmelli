/** @import { LibraryRecord, State } from "../../contract.js" */

/**
 * The record a stopped app offers to continue: the last track of the history, when it is a record of the shelf that kept
 * a position; else, of the records that kept one, the one that last counted a listen, which the history loses when the
 * app opens again. Null with none.
 * @param {State} state
 */
export function resumable(state) {
  const kept = (state.library?.shelf ?? []).filter((each) => each.last_position > 0);
  const last = state.queue?.history?.at(-1)?.ref;
  const none = /** @type {LibraryRecord | null} */ (null);
  const newer = kept.reduce((best, each) => ((each.played_at ?? "") > (best?.played_at ?? "") ? each : best), none);
  return kept.find((each) => `shelf:${each.id}` === last) ?? newer;
}
