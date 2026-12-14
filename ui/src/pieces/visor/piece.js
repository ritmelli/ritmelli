import { notice } from "../../notice.js";
import { dress } from "../../pixel/sheets/visor.js";
import { deckSecond, untilCross } from "../deck/air.js";
import { bpmText, tempoOf } from "../tempo.js";
import { bandsOf } from "./colors.js";
import { STEP_S, ask, askAgain, onWave, waveOf } from "./waves.js";

/** @import { EffectsGrid, EffectsPlan } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Covered } from "../cover.js" */
/** @import { Bands, Color } from "./colors.js" */
/** @import { Wave } from "./waves.js" */
/** @typedef {{shape: Wave | null, seconds: number, gain: number, base: readonly Color[]}} Side */
/**
 * @typedef {{plan: EffectsPlan | null, now: number, out: Wave | null, into: Wave | null, handed: boolean,
 *   secondOf: (u: number) => number}} View
 */
/** @typedef {"both" | "top" | "bottom" | null} Halves */

const NEAR_S = 10;
const DRAG_PX = 3;
const COLUMN_PX = 3;
const BAR_PX = 2.6;
const ROOM_PX = 6;
const PIN_W_PX = 3;
const PIN_H_PX = 3.5;
const NEEDLE_PX = 2;
const CAP_W_PX = 8;
const CAP_H_PX = 2.5;
const GLOW_PX = 10;
const TURN_S = 1.2;
const TURNS = 12;
const LEVELS = 8;
const PITCHED_PCT = 0.05;
const SLOWEST = 0.9;
const HALVINGS = 40;
const STILL_S = 0.015;
const LEAP_S = 0.25;
const OTHER_WAIT_MS = 250;
const NUDGE = 0.1;
const NUDGE_S = 1;
/** @type {Color} */
const DARK = [10, 14, 24];
const DIMMED = [0.34, 0.4, 0.32];
const AXIS = "rgba(255, 255, 255, .22)";
const OVERLAP = ["rgba(162, 86, 255, .14)", "rgba(162, 86, 255, .02)"];
const NEEDLE = "#fff";
const GLOW = "rgba(255, 255, 255, .92)";
const LINE_ALPHA = [0.36, 0.22];
const PIN_ALPHA = [1, 0.65];
/** @type {Map<string, string[][]>} */
const palettes = new Map();

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("piece.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/** @param {number} seconds */
function clock(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  const rest = `${Math.floor(whole / 60) % 60}:${String(whole % 60).padStart(2, "0")}`;
  return whole < 3600 ? rest : `${Math.floor(whole / 3600)}:${rest.padStart(5, "0")}`;
}

/** @param {number} value */
const part = (value) => Math.min(Math.max(value, 0), 1);

/**
 * @param {Color} from
 * @param {Color} to
 * @param {number} share
 * @returns {Color}
 */
function blend(from, to, share) {
  const [r, g, b] = from.map((each, i) => Math.round(each + (to[i] - each) * share));
  return [r, g, b];
}

/**
 * @param {readonly Color[]} base
 * @param {number} gain
 */
function palette(base, gain) {
  const level = Math.round(part(gain) * LEVELS);
  const key = `${base} ${level}`;
  let colors = palettes.get(key);
  if (!colors) {
    const share = 0.56 + (0.44 * level) / LEVELS;
    const dim = base.map((tone, band) => blend(tone, DARK, DIMMED[band]));
    colors = [base, dim].map((tones) => tones.map((tone) => `rgb(${blend(DARK, tone, share).join(", ")})`));
    palettes.set(key, colors);
  }
  return colors;
}

/**
 * @param {EffectsPlan} plan
 * @param {number} u
 */
function reach(plan, u) {
  const { speed, held, ramp, lift } = plan;
  if (u <= held) return u > 0 ? speed * u : u;
  const r = Math.min(u - held, ramp);
  const bent = r && lift * (r / 2 + (ramp / (2 * Math.PI)) * Math.sin((Math.PI * r) / ramp));
  return speed * held + (u - held) + bent;
}

/**
 * Where `curve`, which only grows, reaches `value` between `low` and `high`.
 * @param {(u: number) => number} curve
 * @param {number} value
 * @param {number} low
 * @param {number} high
 */
function inverse(curve, value, low, high) {
  for (let i = 0; i < HALVINGS; i++) {
    const middle = (low + high) / 2;
    if (curve(middle) < value) low = middle;
    else high = middle;
  }
  return (low + high) / 2;
}

/**
 * @param {EffectsPlan} plan
 * @param {number} seconds
 */
function behind(plan, seconds) {
  return seconds <= 0 ? seconds : inverse((u) => reach(plan, u), seconds, 0, seconds / SLOWEST + 1);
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
function outgoing(plan, u) {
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
function outputAt(plan, second) {
  const { at, speed_out: speed, ramp_out: ramp, ramp_out_at: from } = plan;
  const first = rampFrom(plan);
  if (second <= from) return first + second - from;
  if (second >= from + (ramp * (1 + speed)) / 2) return (second - at) / speed;
  return inverse((u) => outgoing(plan, u), second, first, first + ramp);
}

/**
 * @param {EffectsPlan} plan
 * @param {number} u
 */
function gains(plan, u) {
  const cross = untilCross(plan);
  const fall = part((u - cross - plan.hold_out) / Math.max(1e-3, plan.fade_out - plan.hold_out));
  const rise = part((u - cross) / Math.max(1e-3, plan.fade_in));
  const climb = part((u - cross - plan.fade_in) / Math.max(1e-3, plan.full_at - plan.fade_in));
  return [Math.cos((fall * Math.PI) / 2), plan.in_level * Math.sin((rise * Math.PI) / 2) + (1 - plan.in_level) * climb];
}

/**
 * @param {HTMLElement} node
 * @param {string} text
 */
function write(node, text) {
  if (node.textContent !== text) node.textContent = text;
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const { send, mirror, t } = tools;
  root.innerHTML =
    '<p class="caption"></p><span class="elapsed" aria-hidden="true"></span><span class="left" aria-hidden="true"></span>' +
    '<span class="badge" aria-hidden="true" hidden></span><p class="readouts"></p>';
  const [caption, elapsed, left, badge, line] = /** @type {HTMLElement[]} */ ([...root.children]);
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  const brush = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d"));
  root.setAttribute("aria-label", t("visor.label"));
  const percent = new Intl.NumberFormat(document.documentElement.lang, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  /** @type {Wave | null} */
  let wave = null;
  /** @type {Wave | null} */
  let next = null;
  /** @type {Wave | null} */
  let gone = null;
  let onDeck = "";
  let queued = "";
  let goneRef = "";
  let overlapping = false;
  let mark = "";
  let base = 0;
  let since = 0;
  let running = false;
  let looping = false;
  /** @type {[number, number] | null} */
  let jumped = null;
  /** @type {EffectsPlan | null} */
  let bentBy = null;
  let toggled = false;
  let reread = false;
  let nudge = 0;
  /** @type {number | null} */
  let otherSince = null;
  let read = mirror.meter;
  let heardAt = 0;
  let lastAired = -1;
  /** @type {{id: number, x: number, from: number, to: number | null} | null} */
  let drag = null;
  let page = 0;
  let painted = "";
  let markup = "";
  let drawing = 0;
  /** @type {Covered | null} */
  let deckTrack = null;
  /** @type {Covered | null} */
  let upNext = null;
  /** @type {Covered | null} */
  let goneTrack = null;
  let colored = "";
  /** @type {Bands} */
  let bands;

  const length = () => mirror.state.playback?.track?.duration ?? 0;
  /** @param {number} seconds */
  const within = (seconds) => Math.min(Math.max(seconds, 0), length());

  function position(moment = performance.now()) {
    const [from, at] = jumped ?? [base, since];
    const elapsed = running ? (moment - at) / 1000 : 0;
    const run = elapsed + nudge * Math.min(elapsed, NUDGE_S);
    const done = mirror.state.transition?.done;
    const u = done ? behind(done, from - done.start) : 0;
    let seconds = from + (done ? reach(done, u + run) - reach(done, u) : run);
    if (bentBy && seconds > bentBy.ramp_out_at) {
      const start = Math.max(from, bentBy.ramp_out_at);
      const spent = done ? behind(done, start - done.start) - u : start - from;
      const v = outputAt(bentBy, start);
      seconds = start + (outgoing(bentBy, v + run - spent) - outgoing(bentBy, v));
    }
    return looping && length() ? seconds % length() : Math.min(seconds, length() || Infinity);
  }

  const shown = () => drag?.to ?? position();

  /**
   * @param {number} seconds
   * @param {number} span
   * @returns {View}
   */
  function scene(seconds, span) {
    const coming = mirror.state.transition?.coming;
    const done = mirror.state.transition?.done;
    if (done) {
      const now = behind(done, seconds - done.start);
      const ends = untilCross(done) + done.fade_out;
      if (now - span / 2 < Math.max(done.held + done.ramp, ends + TURN_S)) {
        const secondOf = (/** @type {number} */ u) => (u < 0 ? 0 : done.start + reach(done, u));
        return { plan: done, now, out: gone, into: wave, handed: true, secondOf };
      }
    }
    if (coming && outputAt(coming, seconds) > -span) {
      const now = outputAt(coming, seconds);
      return { plan: coming, now, out: wave, into: next, handed: false, secondOf: (u) => outgoing(coming, u) };
    }
    return { plan: null, now: seconds, out: wave, into: wave, handed: false, secondOf: (u) => u };
  }

  let view = scene(0, 0);

  /** @param {EffectsPlan | null} plan */
  function label(plan) {
    let [text, hint] = ["", ""];
    if (plan?.beat) {
      const pct = (plan.speed - 1) * 100;
      const pitch = `${pct > 0 ? "+" : "-"}${percent.format(Math.abs(pct))}`;
      const pitched = Math.abs(pct) >= PITCHED_PCT;
      const [out, into] = [plan.grid_out, plan.grid_in].map((grid) => (grid ? Math.round(grid.bpm) : 0));
      text = t("visor.sync") + (pitched ? ` ${pitch}%` : "");
      hint = t(`visor.beat${out && into ? "_bpm" : ""}${pitched ? "_pitch" : ""}`, { out, in: into, pitch });
    } else if (plan) {
      [text, hint] = [t("visor.fade"), t(plan.reason ? `visor.reason.${plan.reason}` : "visor.volume")];
    }
    write(badge, text);
    badge.hidden = !text;
    badge.classList.toggle("fade", !plan?.beat);
    if (root.title !== hint) root.title = hint;
  }

  /**
   * The line of readouts under the screen: the time of each deck, A on the left and B on the right, the transition, and
   * the tempo of both decks, when one of them has one. And the caption on top of the screen: the kind of the transition
   * while the outgoing track still sounds or a plan is on, else the state of the deck on air.
   * @param {number} seconds
   */
  function readouts(seconds) {
    const { playback, queue, transition } = mirror.state;
    const track = playback?.track;
    const next = queue?.items[0];
    const { coming, done } = transition ?? {};
    const u = done ? behind(done, seconds - done.start) : 0;
    const gone = done && track && u <= untilCross(done) + done.fade_out ? queue?.history?.at(-1) : undefined;
    const air = {
      name: "air",
      time: track ? clock(seconds) : "-:--",
      bpm: coming?.grid_out?.bpm ?? done?.grid_in?.bpm ?? tempoOf(track),
    };
    const cued =
      gone && done
        ? {
            name: "next",
            time: clock(outgoing(done, Math.max(0, u))),
            bpm: done.grid_out?.bpm ?? tempoOf(gone),
          }
        : {
            name: "next",
            time: next ? "0:00" : "-:--",
            bpm: coming?.grid_in?.bpm ?? tempoOf(next),
          };
    const [a, b] = root.parentElement?.querySelector("#next_deck[data-left]") ? [cued, air] : [air, cued];
    const passage = coming
      ? t("mix.transition_in", { time: clock(coming.at - seconds) })
      : gone
        ? t("visor.crossing")
        : track && next && !playback?.repeat
          ? t("visor.ends_in", { time: clock(length() - seconds) })
          : track && playback?.repeat
            ? t("visor.repeating")
            : track
              ? t("visor.no_next")
              : "";
    const html =
      `<span class="${a.name}"><b>A</b>${a.time}</span><span class="${b.name}"><b>B</b>${b.time}</span>` +
      (passage && `<span>${passage}</span>`) +
      (a.bpm || b.bpm ? `<span>${t("visor.bpm", { a: bpmText(a.bpm), b: bpmText(b.bpm) })}</span>` : "");
    if (html !== markup) line.innerHTML = markup = html;
    const plan = gone ? done : coming;
    const status = playback?.error && playback.status !== "playing" ? "error" : playback?.status;
    write(caption, plan ? t(plan.beat ? "visor.beat" : "visor.by_volume") : t(`deck.status.${status}`));
  }

  /**
   * The waveform on the canvas, in px of the page: one column of COLUMN_PX for each STEP_S, the track going out above
   * the axis and the one coming in under it during the transition, and one track mirrored on both sides around it.
   * @param {number} width
   * @param {number} height
   */
  function draw(width, height) {
    const { plan, now, out, into, handed } = view;
    const columns = Math.floor(width / COLUMN_PX);
    const at = Math.floor(now / STEP_S);
    const axis = Math.round(height / 2);
    if (!reducedMotion.matches) page = at - Math.floor(columns / 2);
    else if (at < page + columns * 0.05 || at > page + columns * 0.9) page = at - Math.floor(columns * 0.15);
    const edge = page * STEP_S;
    const ends = plan ? untilCross(plan) + plan.fade_out : 0;
    const turned = handed ? part((edge - ends) / TURN_S) : 0;
    const tint = reducedMotion.matches ? Math.ceil(turned) : Math.round(turned * TURNS) / TURNS;
    const leaving = handed ? bands.gone : bands.deck;
    const entering = handed ? bands.deck.map((color, band) => blend(bands.back[band], color, tint)) : bands.next;

    /**
     * @param {number} u
     * @returns {[Side, Side]}
     */
    const sides = (u) => {
      if (!plan) {
        const whole = { shape: into, seconds: u, gain: 1, base: bands.deck };
        return [whole, whole];
      }
      const [outGain, inGain] = gains(plan, u);
      const going = { shape: out, seconds: outgoing(plan, u), gain: outGain, base: leaving };
      const coming = { shape: into, seconds: plan.start + reach(plan, u), gain: inGain, base: entering };
      return u < 0 ? [going, going] : u > ends ? [coming, coming] : [going, coming];
    };

    /**
     * The three bands of a column from the axis: the low one as tall as the tallest, then the mid and the high over it.
     * @param {Side} side
     * @param {number} x
     * @param {boolean} played
     * @param {number} direction
     */
    const half = ({ shape, seconds, gain, base }, x, played, direction) => {
      const i = Math.floor(seconds / STEP_S + 1e-6);
      if (!shape || i < 0 || i >= shape.count) return;
      const colors = palette(base, gain)[played ? 1 : 0];
      const tall = (0.7 + 0.3 * gain) * (axis - ROOM_PX);
      const [low, mid, high] = [0, 1, 2].map((band) => Math.round(shape.height[shape.bytes[3 * i + band]] * tall));
      [Math.max(low, mid, high), mid, high].forEach((size, band) => {
        brush.fillStyle = colors[band];
        brush.fillRect(x, direction < 0 ? axis - size : axis + 1, BAR_PX, size);
      });
    };

    /**
     * @param {EffectsGrid | null} grid
     * @param {(second: number) => number} placed
     * @param {(u: number) => Halves} halvesAt
     * @param {Color} color
     */
    const beats = (grid, placed, halvesAt, color) => {
      if (!grid) return;
      for (let n = Math.ceil((grid.start - grid.phase) / grid.period); ; n++) {
        const second = grid.phase + n * grid.period;
        const u = placed(second);
        const column = Math.round(u / STEP_S) - page;
        if (second > grid.end || column >= columns) return;
        const halves = halvesAt(u);
        if (column < 0 || !halves) continue;
        const [x, played] = [column * COLUMN_PX + 1, u < now ? 1 : 0];
        const [from, to] = { both: [0, height], top: [0, axis], bottom: [axis, height] }[halves];
        brush.fillStyle = `rgba(${color.join(", ")}, ${LINE_ALPHA[played]})`;
        brush.fillRect(x, from, 1, to - from);
        brush.fillStyle = `rgba(${color.join(", ")}, ${PIN_ALPHA[played]})`;
        if (halves !== "bottom") brush.fillRect(x - 1, 0, PIN_W_PX, PIN_H_PX);
        if (halves !== "top") brush.fillRect(x - 1, height - PIN_H_PX, PIN_W_PX, PIN_H_PX);
      }
    };

    const fill = brush.createLinearGradient(0, axis, 0, height);
    OVERLAP.forEach((color, stop) => fill.addColorStop(stop, color));
    brush.fillStyle = fill;
    brush.fillRect(-page * COLUMN_PX, axis, (Math.max(0, ends) / STEP_S) * COLUMN_PX, height - axis);
    for (let column = 0; column < columns; column++) {
      const [up, down] = sides((page + column) * STEP_S);
      const played = page + column < at;
      half(up, column * COLUMN_PX, played, -1);
      half(down, column * COLUMN_PX, played, 1);
    }
    const slice = mirror.state.transition;
    if (plan?.beat) {
      const ahead = (/** @type {number} */ second) => outputAt(plan, second);
      const back = (/** @type {number} */ second) => behind(plan, second - plan.start);
      beats(plan.grid_out, ahead, (u) => (u < 0 ? "both" : u <= ends ? "top" : null), leaving[2]);
      beats(plan.grid_in, back, (u) => (u < 0 ? null : u <= ends ? "bottom" : "both"), entering[2]);
    } else if (!plan) {
      if (slice?.done?.beat) beats(slice.done.grid_in, (second) => second, () => "both", bands.deck[2]);
      if (slice?.coming?.beat) beats(slice.coming.grid_out, (second) => second, () => "both", bands.deck[2]);
    }
    brush.fillStyle = AXIS;
    brush.fillRect(0, axis, width, 1);
    const needle = (at - page) * COLUMN_PX + BAR_PX / 2;
    brush.save();
    Object.assign(brush, { shadowColor: GLOW, shadowBlur: GLOW_PX, fillStyle: NEEDLE });
    brush.fillRect(needle - NEEDLE_PX / 2, 0, NEEDLE_PX, height);
    for (const y of [0, height - CAP_H_PX]) brush.fillRect(needle - CAP_W_PX / 2, y, CAP_W_PX, CAP_H_PX);
    brush.restore();
    label(plan && ends >= edge && 0 <= edge + columns * STEP_S ? plan : null);
  }

  function render() {
    const seconds = shown();
    const total = length();
    write(elapsed, clock(seconds));
    write(left, total ? `-${clock(Math.ceil(total - seconds))}` : clock(0));
    readouts(seconds);
    const { clientWidth: width, clientHeight: height } = root;
    const ratio = devicePixelRatio;
    view = scene(seconds, Math.floor(width / COLUMN_PX) * STEP_S);
    const counts = `${wave?.count} ${next?.count} ${gone?.count}`;
    const key = `${Math.floor(view.now / STEP_S)} ${mirror.rev} ${counts} ${width} ${height} ${ratio}`;
    if (key === painted) return;
    painted = key;
    const [across, down] = [Math.round(width * ratio), Math.round(height * ratio)];
    if (canvas.width !== across || canvas.height !== down) Object.assign(canvas, { width: across, height: down });
    brush.setTransform(ratio, 0, 0, ratio, 0, 0);
    brush.clearRect(0, 0, width, height);
    draw(width, height);
  }

  /**
   * A frame of the visor, none while the page is hidden. A visor that the search results hide skips its paint, and the
   * frame after they close paints it.
   */
  function tick() {
    drawing = 0;
    if (document.hidden) return;
    if (mirror.meter !== read || otherSince !== null) {
      read = mirror.meter;
      followMeter();
    }
    if (root.checkVisibility({ visibilityProperty: true })) render();
    if (running && wave && wave.count * STEP_S - position() < NEAR_S) askAgain(tools);
    if (running) drawing = requestAnimationFrame(tick);
  }

  function wake() {
    if (!drawing) drawing = requestAnimationFrame(tick);
  }

  function pick() {
    [wave, next] = [waveOf(onDeck), waveOf(queued)];
    gone ??= waveOf(goneRef);
  }

  /**
   * The bands of the tracks of the visor, measured again when one of them changes or the sample of a cover comes, which
   * paints again. The palettes of the covers before go.
   */
  function recolor() {
    const covers = JSON.stringify([deckTrack, upNext, goneTrack].map((track) => [track?.ref, track?.thumb]));
    if (covers === colored) return;
    colored = covers;
    palettes.clear();
    bands = bandsOf({ deck: deckTrack, next: upNext, gone: goneTrack }, () => {
      [colored, painted] = ["", ""];
      recolor();
      wake();
    });
  }

  /** @param {number} seconds */
  function jump(seconds) {
    [jumped, nudge, otherSince] = [[seconds, performance.now()], 0, null];
    wake();
    send("seek", { seconds }).then((reply) => {
      if (reply.ok) return;
      jumped = null;
      notice(reply.error);
      wake();
    });
  }

  function sync() {
    const deck = mirror.state.playback;
    const ref = deck?.track?.ref ?? "";
    const anchored = `${deck?.starting} ${deck?.anchor?.frame} ${deck?.anchor?.seconds}`;
    const go = deck?.status === "playing" && !deck.starting;
    const repeat = Boolean(deck?.repeat);
    const turned = toggled || go !== running;
    if (anchored !== mark) {
      if (mark && !turned) [bentBy, reread] = [null, true];
      [mark, base, since, jumped, toggled] = [anchored, deck?.anchor?.seconds ?? 0, performance.now(), null, false];
      [nudge, otherSince] = [0, null];
    } else if (go !== running || repeat !== looping) {
      [base, since, jumped, toggled, nudge] = [position(), performance.now(), null, turned, 0];
    }
    [running, looping] = [go, repeat];
    if (ref !== onDeck || repeat || !(go || deck?.status === "paused")) bentBy = null;
    const coming = mirror.state.transition?.coming;
    if (!coming) reread = false;
    if (coming && coming.speed_out !== 1 && !reread) bentBy = coming;
    const overlap = mirror.state.transition?.stage === "overlap";
    if (overlap && !overlapping) [gone, goneTrack] = [wave, deckTrack];
    overlapping = overlap;
    [onDeck, queued] = [ref, (coming && mirror.state.queue?.items[0]?.ref) || ""];
    goneRef = (overlap && !gone && mirror.state.queue?.history?.at(-1)?.ref) || "";
    if (overlap) goneTrack ??= mirror.state.queue?.history?.at(-1) ?? null;
    [deckTrack, upNext] = [deck?.track ?? null, (coming && mirror.state.queue?.items[0]) || null];
    recolor();
    ask(tools, queued, goneRef);
    pick();
    wake();
  }

  function followMeter() {
    const heard = mirror.meter;
    const frame = mirror.state.playback?.anchor?.frame ?? 0;
    if (!running || jumped || !heard || heard.frame < frame) return;
    if (heard.aired > frame && otherSince === null) {
      [otherSince, base, since, nudge] = [performance.now(), deckSecond(mirror), heardAt, 0];
    }
    if (otherSince !== null && performance.now() - otherSince < OTHER_WAIT_MS) return;
    const now = position(heardAt);
    const gap = heard.seconds - now;
    const near = Math.abs(gap) < LEAP_S && heard.aired === lastAired;
    const pull = near && Math.abs(gap) >= STILL_S ? Math.min(Math.max(gap, -NUDGE), NUDGE) : 0;
    [base, since, nudge, lastAired] = [near ? now : heard.seconds, heardAt, pull, heard.aired];
  }

  /** @param {PointerEvent} event */
  function drop(event) {
    if (drag?.id !== event.pointerId) return;
    const { to } = drag;
    drag = null;
    root.classList.remove("dragging");
    const column = Math.floor((event.clientX - root.getBoundingClientRect().left) / COLUMN_PX);
    if (event.type === "pointerup") jump(to ?? within(view.secondOf((page + column) * STEP_S)));
    else wake();
  }

  root.addEventListener("pointerdown", (event) => {
    if (event.button || !length()) return;
    event.preventDefault();
    root.setPointerCapture(event.pointerId);
    drag = { id: event.pointerId, x: event.clientX, from: shown(), to: null };
    root.classList.add("dragging");
  });
  root.addEventListener("pointermove", (event) => {
    if (drag?.id !== event.pointerId) return;
    const moved = event.clientX - drag.x;
    if (drag.to === null && Math.abs(moved) <= DRAG_PX) return;
    drag.to = within(drag.from - (moved / COLUMN_PX) * STEP_S);
    render();
  });
  root.addEventListener("pointerup", drop);
  root.addEventListener("pointercancel", drop);
  mirror.subscribe(sync);
  onWave(() => {
    pick();
    wake();
  });
  mirror.hear(() => {
    heardAt = performance.now();
  });
  const again = () => {
    painted = "";
    wake();
  };
  canvas.addEventListener("contextrestored", again);
  document.addEventListener("visibilitychange", again);
  new ResizeObserver(wake).observe(root);
  const found = /** @type {HTMLElement} */ (document.querySelector("#search .found"));
  new MutationObserver(wake).observe(found, { attributeFilter: ["hidden"] });
  sync();
  dress(root, mirror);
  root.append(canvas);
}
