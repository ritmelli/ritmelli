/**
 * The deck on air, as the deck, the hero and the mix read it: the second it is at, a time as a clock, the time to the
 * next transition, the tempo of a beat transition and its pace as text, the tempo it plays at, the plan of a transition
 * read at a second of the track on air, how far the tracks crossed, and the track that went out.
 * From `at`, in seconds of output, the next track plays at `speed` for `held`, goes back to 1 along half a cosine in
 * `ramp`, and plays at 1 after it. The outgoing track plays from `at` to `cross` at `speed_out`. From `cross`, it stays
 * full for `hold_out` and falls along a cosine until `fade_out`; the next one rises along a sine to `in_level` at
 * `fade_in`, then in a straight line to full at `full_at`.
 */

import { bpmText, speedText, tempoOf } from "../tempo.js";

/** @import { EffectsPlan, PlaybackTrack } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const SLOWEST = 0.9;
const HALVINGS = 40;
const SHORTEST_S = 1e-3;
/** The frames of the sound in a second. */
const RATE = 48000;

/**
 * The second of the track on the deck: the meter's while the track plays, else the anchor's. A meter of a track that
 * came on air after the anchor reads the next one, before the state of its handover comes. The track on the deck is
 * then at the second the sound handed it over at, `out_seconds` of the meter, moved on by the frames since the next one
 * came on air, at `speed_out` of the plan coming, or at 1 with none.
 * @param {Tools["mirror"]} mirror
 */
export function deckSecond(mirror) {
  const { playback, transition } = mirror.state;
  const { frame = 0, seconds = 0 } = playback?.anchor ?? {};
  const heard = mirror.meter, speed = transition?.coming?.speed_out ?? 1;
  if (playback?.status !== "playing" || heard === null || heard.frame < frame) return seconds;
  if (heard.aired <= frame) return heard.seconds;
  return heard.out_seconds + (speed * (heard.frame - heard.aired)) / RATE;
}

/**
 * `deckSecond`, never past the end of the track.
 * @param {Tools["mirror"]} mirror
 */
export function position(mirror) {
  return Math.min(deckSecond(mirror), mirror.state.playback?.track?.duration ?? 0);
}

/**
 * The next transition planned, as the track on air nears it: the seconds from `position` to its `at`, never below 0,
 * whether it is a beat transition, and its tempo, as `beatTempo` gives it. Null while no transition is planned.
 * @param {Tools["mirror"]} mirror
 */
export function comingIn(mirror) {
  const coming = mirror.state.transition?.coming;
  return coming ? { seconds: Math.max(0, coming.at - position(mirror)), beat: coming.beat, bpm: beatTempo(coming) } : null;
}

/**
 * The tempo of a beat transition: that of the grid of the track going out, at its own speed, on whose beats the next
 * one falls. Null for a volume transition, which has no grid.
 * @param {EffectsPlan} plan
 */
export function beatTempo(plan) {
  return plan.grid_out?.bpm ?? null;
}

/**
 * The pace of a beat transition as the player and the hero write it: the tempo of `beatTempo` in the text of `key` of
 * the piece, then in parentheses the speed the next track starts at, unless it starts at its own. Empty for a volume
 * transition.
 * @param {EffectsPlan} plan
 * @param {Tools["t"]} t
 * @param {string} key a text of the piece that writes the tempo at `{bpm}`
 */
export function paceText(plan, t, key) {
  const bpm = beatTempo(plan), speed = speedText(plan.speed - 1);
  const tempo = bpm ? t(key, { bpm: bpmText(bpm) }) : "";
  return tempo && speed ? `${tempo} (${speed})` : tempo;
}

/**
 * The tempo of the deck on air: that of the end of the track on air while a transition is coming, else that of the start
 * of the track the last transition brought, else that of the track. With it, how far the track plays from its tempo,
 * while a beat transition still brings it back.
 * @param {Tools["mirror"]} mirror
 */
export function paceOf(mirror) {
  const { coming, done } = mirror.state.transition ?? {};
  const bpm = coming?.grid_out?.bpm ?? done?.grid_in?.bpm ?? tempoOf(mirror.state.playback?.track);
  return { bpm, speed: speedText(done?.beat ? speedAt(done, since(done, position(mirror))) - 1 : 0) };
}

/** @param {number} seconds */
export function clock(seconds) {
  const whole = Math.floor(seconds);
  const [hours, minutes] = [Math.floor(whole / 3600), Math.floor((whole % 3600) / 60)];
  const rest = String(whole % 60).padStart(2, "0");
  return hours ? `${hours}:${String(minutes).padStart(2, "0")}:${rest}` : `${minutes}:${rest}`;
}

/**
 * The seconds the next track played since `start`, `out` seconds of output after `at`.
 * @param {EffectsPlan} plan
 * @param {number} out
 */
function played(plan, out) {
  if (out <= plan.held) return plan.speed * out;
  const back = out - plan.held, ramp = plan.ramp, before = plan.speed * plan.held;
  if (back > ramp) return before + ramp + (plan.lift * ramp) / 2 + (back - ramp);
  return before + back + plan.lift * (back / 2 + (ramp / (2 * Math.PI)) * Math.sin((Math.PI * back) / ramp));
}

/**
 * The seconds of output after `at` when the track on air, the next track of the plan, is at `seconds`; before its
 * start, the silence in front of it runs at 1.
 * @param {EffectsPlan} plan
 * @param {number} seconds
 */
export function since(plan, seconds) {
  const own = seconds - plan.start;
  if (own <= 0) return own;
  let [low, high] = [0, own / SLOWEST + 1];
  for (let i = 0; i < HALVINGS; i++) {
    const middle = (low + high) / 2;
    if (played(plan, middle) < own) low = middle;
    else high = middle;
  }
  return (low + high) / 2;
}

/**
 * @param {EffectsPlan} plan
 * @param {number} out
 */
function speedAt(plan, out) {
  if (out <= 0) return 1;
  if (out <= plan.held) return plan.speed;
  const back = out - plan.held;
  return back <= plan.ramp ? 1 + (plan.lift * (1 + Math.cos((Math.PI * back) / plan.ramp))) / 2 : 1;
}

/**
 * The seconds of output from `at` to `cross`, the seconds of the outgoing track between them played at `speed_out`.
 * @param {EffectsPlan} plan
 */
export function untilCross(plan) {
  return (plan.cross - plan.at) / plan.speed_out;
}

/**
 * How far the crossfader went from the outgoing track to the next one, `out` seconds of output after `at`: the share
 * of the power of the next one, from 0 to 1, or null once the outgoing track is silent.
 * @param {EffectsPlan} plan
 * @param {number} out
 */
export function crossed(plan, out) {
  const crossing = out - untilCross(plan);
  if (crossing > plan.fade_out) return null;
  /**
   * @param {number} part
   * @param {number} whole
   */
  const share = (part, whole) => Math.min(1, Math.max(0, part / Math.max(SHORTEST_S, whole)));
  const rise = share(crossing, plan.fade_in), climb = share(crossing - plan.fade_in, plan.full_at - plan.fade_in);
  const inGain = plan.in_level * Math.sin((rise * Math.PI) / 2) + (1 - plan.in_level) * climb;
  const outGain = Math.cos((share(crossing - plan.hold_out, plan.fade_out - plan.hold_out) * Math.PI) / 2);
  return Math.atan2(inGain, outGain) / (Math.PI / 2);
}

/**
 * While the tracks cross, in the overlap of the transition the deck took, how far the crossfader went at the second of
 * the deck, as `crossed` gives it: null outside the overlap and once the outgoing track is silent. A plan kept after
 * the overlap, as on a lap of Repeat, crosses nothing.
 * @param {Tools["mirror"]} mirror
 */
export function crossedNow(mirror) {
  const { transition } = mirror.state;
  const done = transition?.stage === "overlap" ? transition.done : null;
  return done ? crossed(done, since(done, position(mirror))) : null;
}

/**
 * Follows the track that went out in the transition the deck took, for a piece that calls what it returns at each
 * state: the track on the deck in the last state before the plan of that transition came, kept at each state, as two
 * states can come in one frame. With none seen, as when the page opens during the overlap, it is the last track of the
 * history, where a record deleted from the shelf while it played never goes.
 * @param {Tools["mirror"]} mirror
 * @returns {() => PlaybackTrack | null}
 */
export function outgoingTrack(mirror) {
  let plan = "null";
  /** @type {PlaybackTrack | null} */
  let seen = null;
  /** @type {PlaybackTrack | null} */
  let left = null;
  return () => {
    const { playback, queue, transition } = mirror.state;
    const now = JSON.stringify(transition?.done ?? null);
    if (now !== plan) left = seen;
    [plan, seen] = [now, playback?.track ?? null];
    return left ?? queue?.history.at(-1) ?? null;
  };
}
