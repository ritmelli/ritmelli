/**
 * The deck on air: the second it is at, a time as a clock, the time to the next transition, the tempo of a beat
 * transition and its pace as text, the tempo it plays at, the plan of a transition read at a second of the track on
 * air, how far the tracks crossed, the track that went out, and the status of the deck.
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
/** Seconds around the last audible frame of the outgoing track, including the overlap. */
const BEFORE_S = 15;
export const AFTER_S = 10;
/** @typedef {number | "early" | "crossing" | "complete"} Phase */

/** @param {Tools["mirror"]} mirror */
export function nextOnAir(mirror) {
  return (mirror.meter?.aired ?? 0) > (mirror.state.playback?.anchor?.frame ?? 0);
}

/**
 * The status of the deck, but playing while a slow stream leaves it with no sound, which the state gives as loading:
 * the track still plays, and goes on by itself. A track on its way is told apart by its anchor, at frame 0 until it
 * starts.
 * @param {Tools["mirror"]} mirror
 */
export function deckStatus(mirror) {
  const { status, anchor } = mirror.state.playback ?? {};
  return status === "loading" && anchor?.frame ? "playing" : status;
}

/**
 * The second of the track on the deck: the meter's once the deck started the track and the meter is newer than the
 * anchor, else the anchor's. The anchor is at frame 0 until the deck starts the track, while the meter still reads the
 * track before it. A pause reaches the state before its anchor does. A meter at the frame of a seek in a pause still
 * reads the second before it. A meter of a track that came on air after the anchor reads the next one, before the state
 * of its handover comes. The track on the deck is then at the second the sound handed it over at, `out_seconds` of the
 * meter, moved on by the frames since the next one came on air, at `speed_out` of the plan coming, or at 1 with none.
 * @param {Tools["mirror"]} mirror
 */
export function deckSecond(mirror) {
  const { playback, transition } = mirror.state;
  const { frame = 0, seconds = 0 } = playback?.anchor ?? {};
  const heard = mirror.meter, speed = transition?.coming?.speed_out ?? 1;
  if (!frame || heard === null || heard.frame <= frame) return seconds;
  if (!nextOnAir(mirror)) return heard.seconds;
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
 * The next transition planned and its track: seconds of output left until the next track starts, rounded up,
 * whether it is a beat transition, and its tempo, as `beatTempo` gives it. Null while no transition is planned.
 * @param {Tools["mirror"]} mirror
 */
export function comingIn(mirror) {
  const { coming, stage, qid } = mirror.state.transition ?? {};
  const next = mirror.state.queue?.items[0];
  if (stage !== "armed" || !coming || coming.at <= 0 || !next || next.qid !== qid || mirror.state.playback?.repeat) return null;
  const ahead = Math.max(0, -outputAt(coming, deckSecond(mirror)));
  return { plan: coming, next, ahead, seconds: Math.ceil(ahead), beat: coming.beat, bpm: beatTempo(coming) };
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
  return speed ? `${tempo} (${speed})` : tempo;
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
  return { bpm, speed: speedText(done?.beat ? speedAt(done, since(done, deckSecond(mirror))) - 1 : 0) };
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
function since(plan, seconds) {
  const own = seconds - plan.start;
  if (own <= 0) return own;
  return inverse((u) => played(plan, u), own, 0, own / SLOWEST + 1);
}

/**
 * Where `curve`, which only grows, reaches `value` between `low` and `high`.
 * @param {(u: number) => number} curve
 * @param {number} value
 * @param {number} low
 * @param {number} high
 */
export function inverse(curve, value, low, high) {
  for (let i = 0; i < HALVINGS; i++) {
    const middle = (low + high) / 2;
    if (curve(middle) < value) low = middle;
    else high = middle;
  }
  return (low + high) / 2;
}

/**
 * The seconds of output after `at` when the outgoing ramp starts: it ends before `at`, and from its end the outgoing
 * track plays at `speed_out`.
 * @param {EffectsPlan} plan
 */
function rampFrom(plan) {
  const { at, speed_out: speed, ramp_out: ramp, ramp_out_at: from } = plan;
  return (from + (ramp * (1 + speed)) / 2 - at) / speed - ramp;
}

/**
 * The second of the outgoing track `u` seconds of output after `at`: at 1 until `ramp_out_at`, from 1 to `speed_out`
 * on a half cosine of `ramp_out`, and at `speed_out` from there.
 * @param {EffectsPlan} plan
 * @param {number} u
 */
export function outgoing(plan, u) {
  const { at, speed_out: speed, ramp_out: ramp, ramp_out_at: from } = plan;
  const r = u - rampFrom(plan);
  if (r <= 0) return from + r;
  if (r >= ramp) return at + speed * u;
  return from + r + (speed - 1) * (r / 2 - (ramp / (2 * Math.PI)) * Math.sin((Math.PI * r) / ramp));
}

/**
 * The seconds of output after `at` when the outgoing track is at `second`.
 * @param {EffectsPlan} plan
 * @param {number} second
 */
export function outputAt(plan, second) {
  const { at, speed_out: speed, ramp_out: ramp, ramp_out_at: from } = plan;
  const first = rampFrom(plan);
  if (second <= from) return first + second - from;
  if (second >= from + (ramp * (1 + speed)) / 2) return (second - at) / speed;
  return inverse((u) => outgoing(plan, u), second, first, first + ramp);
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

/** @param {EffectsPlan} plan */
export function untilSilent(plan) {
  return Math.max(0, untilCross(plan) + plan.fade_out);
}

/**
 * How far the crossfader went from the outgoing track to the next one, `out` seconds of output after `at`: the share
 * of the power of the next one, from 0 to 1, or null once the outgoing track is silent.
 * @param {EffectsPlan} plan
 * @param {number} out
 */
function crossed(plan, out) {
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
  return done ? crossed(done, since(done, deckSecond(mirror))) : null;
}

/**
 * The live view follows the deck clock, so a pause also holds the countdown and the last beats. Keep the outgoing
 * track at each state. History can advance even when the page misses a cut between copies of the same track.
 * At the history limit a new last track replaces the oldest. Deleting a record shortens history without a handover.
 * When a deleted record skips history, keep the last track the page saw instead.
 * The dock and the next line use crossedNow for the actual overlap.
 * The carousel ends at silence. The ambient sweeps across the full preview, even on a cut.
 * @param {Tools["mirror"]} mirror
 * @param {(out: PlaybackTrack | null, into: PlaybackTrack | null, plan: EffectsPlan | null, continuous: boolean) => void} [handover]
 */
export function liveTransition(mirror, handover) {
  let plan = "null", size = 0, latest = "", overlapping = false, repeated = false;
  /** @type {PlaybackTrack | null} */
  let seen = null;
  /** @type {PlaybackTrack | null} */
  let left = null;
  function remember() {
    const { playback, queue, transition } = mirror.state;
    const last = queue?.history?.at(-1) ?? null;
    const count = queue?.history?.length ?? 0;
    const recorded = last?.video ?? last?.ref ?? "";
    const advanced = count > size || (count === size && recorded !== latest);
    const now = JSON.stringify(transition?.done ?? null);
    const crossing = transition?.stage === "overlap";
    const track = playback?.track ?? null;
    const previous = seen?.video ?? seen?.ref;
    const changed = (track?.video ?? track?.ref) !== previous;
    if (advanced || now !== plan || (crossing && !overlapping) || changed) {
      left = advanced ? last : seen;
      handover?.(left, track, transition?.done ?? null, !advanced || recorded === previous);
      repeated = false;
    }
    if (playback?.repeat && !crossing) repeated = true;
    [plan, size, latest, seen, overlapping] = [now, count, recorded, track, crossing];
  }
  mirror.subscribe(remember);
  remember();
  return (tail = AFTER_S) => {
    const { playback, transition } = mirror.state;
    const track = playback?.track, status = deckStatus(mirror);
    if (!track || playback.starting || (status !== "playing" && status !== "paused")) return null;
    const { done, stage } = transition ?? {};
    const preview = comingIn(mirror);
    if (preview) {
      const audible = Math.round((preview.ahead + untilSilent(preview.plan)) * RATE) / RATE;
      if (audible <= BEFORE_S) {
        const blend = 1 - audible / BEFORE_S;
        return { plan: preview.plan, out: track, into: preview.next, phase: preview.seconds, progress: 0.2 * blend, blend };
      }
    }
    if (!done || done.at <= 0 || repeated) return null;
    // At handover the first clock sample can fall just short of start. Dropping the view for that
    // single frame would also release the waveform that the old deck just stopped serving.
    const offset = since(done, deckSecond(mirror));
    const elapsed = stage === "overlap" ? Math.max(0, offset) : offset;
    const after = elapsed - untilSilent(done);
    if (elapsed < 0 || after >= tail) return null;
    // A long overlap can hand over before the covers move. Keep both waves and the outgoing background.
    if (Math.round(after * RATE) < -BEFORE_S * RATE) {
      return { plan: done, out: left, into: track, phase: /** @type {Phase} */ ("early"), progress: 0, blend: 0 };
    }
    const share = stage === "overlap" ? crossed(done, elapsed) : null;
    const progress = share === null ? 0.8 + 0.2 * Math.max(0, after / AFTER_S) : 0.2 + 0.6 * share;
    const out = left;
    /** @type {Phase} */
    const phase = share === null ? "complete" : "crossing";
    return { plan: done, out, into: track, phase, progress, blend: Math.min(1, Math.max(0, 1 + after / BEFORE_S)) };
  };
}

/** @param {ReturnType<ReturnType<typeof liveTransition>>} view */
export function pairOf(view) {
  return view?.phase === "early" || view?.phase === "complete" ? null : view;
}

/**
 * @param {Phase} phase
 * @param {Tools["t"]} t
 */
export function transitionText(phase, t) {
  if (typeof phase === "number") return t("deck.in_seconds", { seconds: phase });
  return t("deck.crossing_now");
}
