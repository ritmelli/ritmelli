/** @import { LibraryRecord, State } from "../../contract.js" */

const RESUME_PAST_SECONDS = 5;
const RESUME_LEFT_SECONDS = 10;

/**
 * Whether a record stopped far enough from its start, and from its end when its length is known, to go on from there. The
 * limits are those of the Continue listening row of v0.7.0, which left out a record of unknown length.
 * @param {LibraryRecord} record
 */
export function canResume({ last_position: at, duration }) {
  return at > RESUME_PAST_SECONDS && (duration === null || duration - at > RESUME_LEFT_SECONDS);
}

/**
 * The record a stopped app offers to continue: the last track of the history, when it is a record of the shelf that can
 * resume; else, of the records that can, the one that last counted a listen, which the history loses when the app opens
 * again. Null with none.
 * @param {State} state
 */
export function resumable(state) {
  const kept = (state.library?.shelf ?? []).filter(canResume);
  const last = state.queue?.history?.at(-1)?.ref;
  const none = /** @type {LibraryRecord | null} */ (null);
  const newer = kept.reduce((best, each) => ((each.played_at ?? "") > (best?.played_at ?? "") ? each : best), none);
  return kept.find((each) => `shelf:${each.id}` === last) ?? newer;
}
