import { notice } from "../../notice.js";
import { AFTER_S, deckSecond, deckStatus, inverse, liveTransition, nextOnAir, outgoing, outputAt, untilCross, untilSilent } from "../deck/air.js";
import { seen } from "../seen.js";
import { bandsOf } from "./colors.js";
import { AXIS, CAP_W_PX, PIN_H_PX, PIN_W_PX, ZOOM_S, overview } from "./overview.js";
import { STEP_S, ask, hush, isKept, onWave, waveOf } from "./waves.js";

/** @import { EffectsGrid, EffectsPlan } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Covered } from "../cover.js" */
/** @import { Bands, Color } from "./colors.js" */
/** @import { Summary } from "./overview.js" */
/** @import { Wave } from "./waves.js" */
/** @typedef {{shape: Wave | null, seconds: number, gain: number, base: readonly Color[]}} Side */
/**
 * @typedef {{plan: EffectsPlan | null, now: number, out: Wave | null, into: Wave | null,
 *   secondOf: (u: number) => number, history: Mix[]}} View
 * @typedef {{plan: EffectsPlan, out: Covered, into: Covered, end: number}} Mix
 */
/** @typedef {"both" | "top" | "bottom" | null} Halves */

const DRAG_PX = 3;
const COLUMN_PX = 2;
const BAR_PX = 1.7;
const PHONE_COLUMN_PX = 1.5;
const PHONE_BAR_PX = 1.3;
const ROOM_PX = 6;
const NEEDLE_PX = 2;
const CAP_H_PX = 2.5;
const GLOW_PX = 10;
const TURN_S = 1.2;
const TURNS = 12;
const LEVELS = 8;
const PITCHED_PCT = 0.05;
const SLOWEST = 0.9;
const STILL_S = 0.015;
const LEAP_S = 0.25;
const OTHER_WAIT_MS = 250;
const NUDGE = 0.1;
const NUDGE_S = 1;
/** @type {Color} */
const DARK = [10, 14, 24];
const DIMMED = [0.34, 0.4, 0.32];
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
 * @param {EffectsPlan} plan
 * @param {number} seconds
 */
function behind(plan, seconds) {
  return seconds <= 0 ? seconds : inverse((u) => reach(plan, u), seconds, 0, seconds / SLOWEST + 1);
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
 * The visor, as the approved prototype of the glass desk draws it in the hero: the waveforms alone, with the kind of
 * the transition it shows in its title. On the phone, as in the approved prototype, it draws narrower columns, of
 * PHONE_COLUMN_PX, so a narrow screen still shows the beats around the needle; it asks for waveforms only while a
 * transition is armed or in view, and moves the track on air only when a drag passed DRAG_PX, never on a
 * tap that stays put. Return the same view of the transition to the hero so it keeps the visor in
 * place for as long as the outgoing waveform is still on the screen.
 * @param {HTMLElement} root
 * @param {Tools} tools
 * @param {Summary} [summary] The desk's bars and progress control.
 */
export function mount(root, tools, summary) {
  const { send, mirror, t } = tools;
  const phone = mirror.role === "phone";
  const [columnPx, barPx] = phone ? [PHONE_COLUMN_PX, PHONE_BAR_PX] : [COLUMN_PX, BAR_PX];
  const canvas = document.createElement("canvas");
  canvas.setAttribute("aria-hidden", "true");
  // Prefer a CPU surface for the thousands of small, translucent rectangles in each moving frame.
  const brush = /** @type {CanvasRenderingContext2D} */ (canvas.getContext("2d", { willReadFrequently: true }));
  root.setAttribute("aria-label", t("visor.label"));
  const percent = new Intl.NumberFormat(document.documentElement.lang, {
    minimumFractionDigits: 1,
    maximumFractionDigits: 1,
  });
  /** @param {number} width */
  const leftSpan = (width) => Math.ceil(width / (2 * columnPx)) * STEP_S;
  /** @type {Mix[]} */
  const mixes = [];
  const transition = liveTransition(mirror, phone ? undefined : (out, into, plan, continuous) => {
    if (!out || !into || !plan || plan.at <= 0) {
      mixes.length = 0;
      return;
    }
    if (!continuous) mixes.length = 0;
    mixes.unshift({ plan, out, into, end: plan.start + reach(plan, untilSilent(plan)) });
    // Keep only mixes that could still reach the left edge, even after widening a paused window.
    const width = Math.max(window.innerWidth, window.screen.width);
    let second = plan.start - leftSpan(width);
    for (const [i, mix] of mixes.entries()) {
      if (second > mix.end) {
        mixes.length = i;
        break;
      }
      second = outgoing(mix.plan, second - mix.plan.start);
    }
  });
  // The bars keep their width even after the live canvas leaves. A paused resize can change the end of the tail.
  const zoomAt = () => Math.max(AFTER_S, leftSpan(summary?.width ?? 0));
  // Keep the drag preview in the slot until release, unless the next pair of covers is due.
  const liveNow = () => transition(drag && summary ? Infinity
    : zoomAt() + (summary && !reducedMotion.matches ? ZOOM_S : 0));
  /** @type {ReturnType<typeof overview> | null} */
  let scale = null;
  let mark = "";
  let base = 0;
  let since = 0;
  let running = false;
  let looping = false;
  /** @type {[number, number] | null} */
  let jumped = null;
  let nudge = 0;
  /** @type {number | null} */
  let otherSince = null;
  let read = mirror.meter;
  let heardAt = 0;
  let lastAired = -1;
  /** @type {{id: number, x: number, from: number, to: number | null, step: number, clicked: number, zoom: boolean} | null} */
  let drag = null;
  let page = 0;
  let shift = 0;
  let painted = "";
  let drawing = 0;
  let colored = "";
  /** @type {Bands} */
  let bands;
  /** @type {Bands[]} */
  let prior;

  const length = () => mirror.state.playback?.track?.duration ?? 0;
  /** @param {number} seconds */
  const within = (seconds) => Math.min(Math.max(seconds, 0), length());

  function position(moment = performance.now()) {
    const [from, at] = jumped ?? [base, since];
    const elapsed = running ? (moment - at) / 1000 : 0;
    const run = elapsed + nudge * Math.min(elapsed, NUDGE_S);
    const done = mirror.state.transition?.done;
    const u = done ? behind(done, from - done.start) : 0;
    const seconds = from + (done ? reach(done, u + run) - reach(done, u) : run);
    return looping && length() ? seconds % length() : Math.min(seconds, length() || Infinity);
  }

  const shown = () => drag?.to ?? position();

  /**
   * Both sides use the same output timeline. The needle and a seek belong to the outgoing track before the
   * handover and to the incoming track afterwards, including a change of speed on either side.
   * @param {number} seconds
   * @returns {View}
   */
  function scene(seconds) {
    const live = liveNow();
    const deck = live?.into ?? mirror.state.playback?.track ?? null;
    const history = !live ? [] : typeof live.phase === "number" ? mixes : mixes.slice(1);
    recolor(deck, live?.out ?? null, history);
    const into = waveOf(deck?.ref ?? "");
    if (!live) return { plan: null, now: seconds, out: into, into, secondOf: (u) => u, history };
    const { plan } = live;
    const out = waveOf(live.out?.ref ?? "");
    const before = typeof live.phase === "number";
    const now = before ? outputAt(plan, seconds) : behind(plan, seconds - plan.start);
    const secondOf = (/** @type {number} */ u) =>
      before ? outgoing(plan, u) : plan.start + reach(plan, Math.max(0, u));
    return { plan, now, out, into, secondOf, history };
  }

  let view = scene(0);

  /** @param {EffectsPlan | null} plan */
  function label(plan) {
    let hint = "";
    if (plan?.beat) {
      const pct = (plan.speed - 1) * 100;
      const pitch = `${pct > 0 ? "+" : "-"}${percent.format(Math.abs(pct))}`;
      const pitched = Math.abs(pct) >= PITCHED_PCT;
      const [out, into] = [plan.grid_out, plan.grid_in].map((grid) => (grid ? Math.round(grid.bpm) : 0));
      hint = t(`visor.beat${out && into ? "_bpm" : ""}${pitched ? "_pitch" : ""}`, { out, in: into, pitch });
    } else if (plan) {
      hint = t(plan.reason ? `visor.reason.${plan.reason}` : "visor.volume");
    }
    if (root.title !== hint) root.title = hint;
  }

  /**
   * The waveform on the canvas, in px of the page: one column of columnPx for each STEP_S, the track going out above
   * the axis and the one coming in under it during the transition, and one track mirrored on both sides around it.
   * @param {number} width
   * @param {number} height
   */
  function draw(width, height) {
    const { plan, now, out, into, history } = view;
    const columns = Math.floor(width / columnPx);
    const cursor = now / STEP_S, at = Math.floor(cursor);
    const axis = Math.round(height / 2);
    if (!reducedMotion.matches) page = at - Math.floor(columns / 2);
    else if (at < page + columns * 0.05 || at > page + columns * 0.9) page = at - Math.floor(columns * 0.15);
    const edge = page * STEP_S;
    const ends = plan ? untilSilent(plan) : 0;
    // Keep samples and beats on their integer columns. Slide the surface between samples under a fixed needle.
    shift = reducedMotion.matches ? 0 : (cursor - at) * columnPx;
    const limit = Math.ceil((width + shift) / columnPx);
    const turned = part((edge - ends) / TURN_S);
    const tint = reducedMotion.matches ? Math.ceil(turned) : Math.round(turned * TURNS) / TURNS;
    const leaving = bands.gone;
    const entering = bands.deck.map((color, band) => blend(bands.back[band], color, tint));
    const preview = drag?.to ?? null;
    const elapsed = now - ends - zoomAt();
    const zoom = elapsed > 0 || (drag?.zoom && preview !== null);
    const needle = (at - page) * columnPx + barPx / 2;
    if (plan && summary && zoom && !reducedMotion.matches && summary.levels.length && summary.span && summary.slot.contains(root)) {
      scale = overview(brush, summary, into, palette(entering, 1), {
        width, height, elapsed, seconds: preview ?? view.secondOf(now), dragging: preview !== null, columnPx, barPx, axis, room: ROOM_PX, shift, needle,
        first: view.secondOf(now - (needle / columnPx) * STEP_S),
        finish: view.secondOf(ends + zoomAt() + ZOOM_S),
      }, plan.grid_in);
      label(null);
      return;
    }
    if (scale && summary) {
      summary.slot.style.removeProperty("--overview");
      scale = null;
    }
    brush.save();
    brush.translate(-shift, 0);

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
      let going = { shape: out, seconds: outgoing(plan, u), gain: outGain, base: leaving };
      if (u < 0) {
        // Walk the visible mixes backwards. A split column uses both tracks at the same output time.
        for (const [i, mix] of history.entries()) {
          if (going.seconds > mix.end) break;
          const shape = waveOf(mix.out.ref);
          if (!shape) break;
          const mixAt = behind(mix.plan, going.seconds - mix.plan.start);
          const [fall, rise] = gains(mix.plan, mixAt);
          const old = { shape, seconds: outgoing(mix.plan, mixAt), gain: fall, base: prior[i].gone };
          if (mixAt >= 0) return [old, { ...going, gain: rise, base: prior[i].back }];
          going = old;
        }
        return [going, going];
      }
      const coming = { shape: into, seconds: plan.start + reach(plan, u), gain: inGain, base: entering };
      return u > ends ? [coming, coming] : [going, coming];
    };

    /**
     * The three bands of a column from the axis: the low one as tall as the tallest, then the mid and the high over it.
     * @param {Side} side
     * @param {number} x
     * @param {boolean} played
     * @param {number} direction
     */
    const half = ({ shape, seconds, gain, base: tones }, x, played, direction) => {
      const i = Math.floor(seconds / STEP_S + 1e-6);
      if (!shape || i < 0 || i >= shape.count) return;
      const colors = palette(tones, gain)[played ? 1 : 0];
      const tall = (0.7 + 0.3 * gain) * (axis - ROOM_PX);
      const [low, mid, high] = [0, 1, 2].map((band) => Math.round(shape.height[shape.bytes[3 * i + band]] * tall));
      [Math.max(low, mid, high), mid, high].forEach((size, band) => {
        brush.fillStyle = colors[band];
        brush.fillRect(x, direction < 0 ? axis - size : axis + 1, barPx, size);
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
        if (second > grid.end || column >= limit) return;
        const halves = halvesAt(u);
        if (column < 0 || !halves) continue;
        const [x, played] = [column * columnPx + 1, u < now ? 1 : 0];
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
    brush.fillRect(-page * columnPx, axis, (ends / STEP_S) * columnPx, height - axis);
    for (let column = 0; column < limit; column++) {
      const [up, down] = sides((page + column) * STEP_S);
      const played = page + column < at;
      half(up, column * columnPx, played, -1);
      half(down, column * columnPx, played, 1);
    }
    if (plan?.beat) {
      const ahead = (/** @type {number} */ second) => outputAt(plan, second);
      const back = (/** @type {number} */ second) => behind(plan, second - plan.start);
      beats(plan.grid_out, ahead, (u) => (u < 0 ? "both" : u <= ends ? "top" : null), leaving[2]);
      beats(plan.grid_in, back, (u) => (u < 0 ? null : u <= ends ? "bottom" : "both"), entering[2]);
    }
    brush.restore();
    brush.fillStyle = AXIS;
    brush.fillRect(0, axis, width, 1);
    brush.save();
    Object.assign(brush, { shadowColor: GLOW, shadowBlur: GLOW_PX, fillStyle: NEEDLE });
    brush.fillRect(needle - NEEDLE_PX / 2, 0, NEEDLE_PX, height);
    for (const y of [0, height - CAP_H_PX]) brush.fillRect(needle - CAP_W_PX / 2, y, CAP_W_PX, CAP_H_PX);
    brush.restore();
    label(plan && ends >= edge && 0 <= edge + columns * STEP_S ? plan : null);
  }

  function render() {
    const seconds = shown();
    const { clientWidth: width, clientHeight: height } = root;
    const ratio = devicePixelRatio;
    view = scene(seconds);
    const moment = reducedMotion.matches ? Math.floor(view.now / STEP_S) : view.now;
    const key = `${moment} ${drag?.to} ${mirror.rev} ${width} ${height} ${ratio}`;
    if (key === painted) return;
    painted = key;
    const [across, down] = [Math.round(width * ratio), Math.round(height * ratio)];
    if (canvas.width !== across || canvas.height !== down) Object.assign(canvas, { width: across, height: down });
    brush.setTransform(ratio, 0, 0, ratio, 0, 0);
    brush.clearRect(0, 0, width, height);
    draw(width, height);
  }

  /**
   * A frame of the visor, none while the page is hidden. A visor out of sight, as while the hero shows no live
   * transition, asks for no frame, and the observer of its size wakes it when it shows again.
   */
  function tick() {
    drawing = 0;
    if (document.hidden) return;
    if (mirror.meter !== read || otherSince !== null) {
      read = mirror.meter;
      followMeter();
    }
    if (!seen(root)) return;
    render();
    if (running) drawing = requestAnimationFrame(tick);
  }

  function wake() {
    if (!drawing) drawing = requestAnimationFrame(tick);
  }

  /**
   * @param {Covered | null} deckTrack
   * @param {Covered | null} goneTrack
   * @param {Mix[]} history
   */
  function recolor(deckTrack, goneTrack, history) {
    const covers = JSON.stringify([deckTrack, goneTrack, ...history.map((mix) => mix.out)].map((track) => [track?.ref, track?.thumb]));
    if (covers === colored) return;
    colored = covers;
    palettes.clear();
    const ready = () => {
      [colored, painted] = ["", ""];
      wake();
    };
    bands = bandsOf({ deck: deckTrack, gone: goneTrack }, ready);
    prior = history.map(({ into, out }) => bandsOf({ deck: into, gone: out }, ready));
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

  function clearDrag() {
    drag = null;
    root.classList.remove("dragging");
  }

  function sync() {
    const deck = mirror.state.playback;
    const anchored = `${deck?.starting} ${deck?.anchor?.frame} ${deck?.anchor?.seconds}`;
    const go = deckStatus(mirror) === "playing" && !deck?.starting;
    const repeat = Boolean(deck?.repeat);
    if (anchored !== mark) {
      clearDrag();
      [mark, base, since, jumped] = [anchored, deck?.anchor?.seconds ?? 0, performance.now(), null];
      [nudge, otherSince] = [0, null];
    } else if (go !== running || repeat !== looping) {
      [base, since, jumped, nudge] = [position(), performance.now(), null, 0];
    }
    [running, looping] = [go, repeat];
    const coming = mirror.state.transition?.coming;
    const live = liveNow();
    const next = mirror.state.queue?.items[0]?.ref ?? "";
    // A jump drops the plan until it is made again. A record of the shelf, drawn whole from its file, stays kept.
    const queued = coming || (next.startsWith("shelf:") && isKept(next)) ? next : "";
    const gone = live && live.plan !== coming ? live.out?.ref : "";
    if (repeat && mirror.state.transition?.stage !== "overlap") mixes.length = 0;
    // Widening the desk can bring the last beats back into view after the old stream has closed.
    const earlier = mixes.map((mix) => mix.out.ref).filter(isKept);
    if (phone && !live && !coming) hush();
    else ask(tools, queued, gone ?? "", ...earlier);
    wake();
  }

  function followMeter() {
    const heard = mirror.meter;
    const frame = mirror.state.playback?.anchor?.frame ?? 0;
    if (!running || jumped || !heard || heard.frame < frame) return;
    if (nextOnAir(mirror) && otherSince === null) {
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
    const { to, clicked } = drag;
    clearDrag();
    if (event.type !== "pointerup" || nextOnAir(mirror) || (phone && to === null)) wake();
    else jump(to ?? within(clicked));
    summary?.refresh();
  }

  // The hero stays in place when the next preview moves the visor under the two covers.
  const capture = summary?.hero ?? root;
  root.addEventListener("pointerdown", (event) => {
    if (event.button || !length()) return;
    if (event.pointerType === "touch") event.preventDefault();
    capture.setPointerCapture(event.pointerId);
    const x = event.clientX - root.getBoundingClientRect().left;
    const column = Math.floor((x + shift) / columnPx);
    drag = {
      id: event.pointerId, x: event.clientX, from: shown(), to: null,
      step: scale?.step ?? STEP_S / columnPx, zoom: Boolean(scale),
      // A stationary pointer can cross many seconds as the view pulls back before release.
      clicked: scale?.secondAt(x) ?? view.secondOf((page + column) * STEP_S),
    };
    root.classList.add("dragging");
  });
  // Not at the pointerdown of a mouse: that would keep its mousedown, which has the count, from second_press.js.
  root.addEventListener("mousedown", (event) => {
    if (!event.button && length()) event.preventDefault();
  });
  capture.addEventListener("pointermove", (event) => {
    if (drag?.id !== event.pointerId) return;
    const moved = event.clientX - drag.x;
    if (drag.to === null && Math.abs(moved) <= DRAG_PX) return;
    drag.to = within(drag.from - moved * drag.step);
    render();
  });
  capture.addEventListener("pointerup", drop);
  capture.addEventListener("pointercancel", drop);
  capture.addEventListener("lostpointercapture", drop);
  mirror.subscribe(sync);
  mirror.hear(() => {
    heardAt = performance.now();
    if (phone && !mirror.state.transition?.coming && !liveNow()) hush();
  });
  const again = () => {
    painted = "";
    wake();
  };
  onWave(again);
  reducedMotion.addEventListener("change", () => {
    summary?.refresh();
    again();
  });
  canvas.addEventListener("contextrestored", again);
  document.addEventListener("visibilitychange", again);
  new ResizeObserver(again).observe(root);
  sync();
  root.append(canvas);
  return liveNow;
}
