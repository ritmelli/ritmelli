import { told } from "../../notice.js";
import { picture } from "../cover.js";
import { beatTempo, clock, comingIn, crossedNow, position } from "../deck/air.js";
import { pageKeys } from "../deck/keys.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { scrollBehavior } from "../motion.js";
import { partOf } from "../part.js";
import { toldStart } from "../play.js";
import { refract } from "../refraction.js";
import "../sheen.js";
import { bpmText } from "../tempo.js";
import { splitTitle, splitTrack } from "../title.js";

/** @import { Tools } from "../../main.js" */

const TAGS = `<span class="tag tempo"><span class="divider"></span><span class="label"></span></span>
<span class="tag"><span class="divider"></span><span class="label"><span class="kind"></span> <span class="countdown"></span></span></span>`;

const MARKUP = `<div class="buttons">
<button class="previous sheen" type="button">${icon("previous")}</button>
<button class="toggle sheen" type="button">${icon("play")}${icon("pause")}</button>
<button class="next sheen" type="button">${icon("next")}</button>
<button class="repeat sheen" type="button" aria-pressed="false">${icon("repeat")}</button>
</div><span class="divider"></span>
<div class="middle"><button class="next-up sheen" type="button"><span class="thumb"></span><span class="meta"><span class="line"><span class="words"><small></small> <strong></strong></span><span class="duration"></span><span class="percent"></span></span><span class="crossed"></span></span>
${TAGS}</button>
<button class="on-deck sheen" type="button"><span class="thumb"></span><span class="meta"><strong></strong><small></small><span class="time"></span></span>${TAGS}</button></div>
<span class="divider"></span>
<div class="right"><button class="autoplay sheen" type="button" aria-pressed="false"><span></span></button>
<button class="queue sheen" type="button">${icon("queue")}<span></span></button></div>`;

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/**
 * The dock of the desk, the raised glass at one height in every state, as the approved prototype of the glass desk
 * draws it: previous, play or pause, next and repeat; in the middle the first of the queue with its cover and duration,
 * or Ready to play with nothing on the deck, whose click opens the queue; at the right the Autoplay switch
 * and the button of the queue with its count. With nothing on the deck nor in the history, play plays the first of the
 * queue, or with an empty shelf opens the search. Space does on the whole page what play does, and Esc stops the deck.
 * While a track is on the deck and the column has scrolled `#hero` out of sight, the middle shows that track, with its
 * artist and a thin bar of its time, and its click scrolls back to the hero. The two middles cross-fade, or swap at
 * once with reduced motion, and the one that leaves hands its focus to the other. A hidden hero is never out of sight;
 * the dock reads the hero again each time its box changes size, as when it shows out of sight. While the tracks cross,
 * wherever the hero is, the first middle shows the track coming in, with how far the crossfader went, in a percent and
 * a thin bar, and with the hero out of sight its click scrolls back to the hero in place of opening the queue.
 * Where there is room, both middles show the planned transition over its countdown, then the tempo beside it for SYNC.
 * During the crossing the countdown goes, and in a narrow middle of the two-column layout the kind goes too.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.className = "glass-raised";
  root.innerHTML = MARKUP;
  root.setAttribute("data-takes-records", "");
  refract(root, "raised");
  const part = (/** @type {string} */ selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [nextUp, thumb, small, strong, autoplay, count] =
    [".next-up", ".next-up .thumb", ".next-up small", ".next-up strong", ".autoplay", ".queue span"].map(part);
  const [onDeck, deckThumb, song, artist, time] =
    [".on-deck", ".on-deck .thumb", ".on-deck strong", ".on-deck small", ".on-deck .time"].map(part);
  const [duration, percent, crossed] = [".duration", ".percent", ".crossed"].map(part);
  const tags = [".next-up", ".on-deck"].map((side) => ({
    tempo: part(`${side} .tempo .label`),
    kind: part(`${side} .kind`),
    countdown: part(`${side} .countdown`),
  }));
  const hero = /** @type {HTMLElement} */ (document.querySelector("#hero"));
  let heroGone = false;
  const buttons = transport(root, { send, mirror, t }, () => {
    const first = mirror.state.queue?.items[0];
    if (first) return { title: t("deck.play"), run: () => toldStart(send("play_queued", { qid: first.qid }), mirror) };
    if (mirror.state.library?.shelf.length) return null;
    return { title: t("dock.search"), run: () => document.dispatchEvent(new Event("ritmelli:open-search")) };
  });
  pageKeys({ send, mirror, t }, buttons.toggle);

  /**
   * @param {HTMLElement} line
   * @param {string} text
   */
  const write = (line, text) => {
    if (line.textContent !== text) line.textContent = text;
  };

  /**
   * @param {HTMLElement} bar
   * @param {number} filled
   */
  const fill = (bar, filled) => {
    const width = filled.toFixed(3);
    if (bar.style.getPropertyValue("--f") !== width) bar.style.setProperty("--f", width);
  };

  /**
   * What moves with the second of the deck: the bars, the percent, the time to the transition coming, and the crossing,
   * which ends once the track going out is silent.
   */
  function tick() {
    const track = mirror.state.playback?.track;
    const crossing = track ? crossedNow(mirror) : null;
    if (root.hasAttribute("data-crossing") !== (crossing !== null)) {
      draw();
      return;
    }
    fill(time, track?.duration ? position(mirror) / track.duration : 0);
    if (crossing !== null) {
      fill(crossed, crossing);
      write(percent, `${Math.round(crossing * 100)}%`);
    }
    const coming = comingIn(mirror);
    const remaining = coming ? t("dock.in_time", { time: clock(coming.seconds) }) : "";
    for (const tag of tags) write(tag.countdown, remaining);
  }

  function draw() {
    const { playback, queue, library, transition, autoplay: similar } = mirror.state;
    const [track, first] = [playback?.track, queue?.items[0]];
    const crossing = track ? crossedNow(mirror) : null;
    const named = track ? splitTrack(track, library) : null;
    buttons.draw();
    root.toggleAttribute("data-crossing", crossing !== null);
    const shown = crossing !== null ? track : track ? first : undefined;
    if (shown) picture(thumb, shown, true);
    thumb.hidden = !shown;
    write(small, !track ? "" : t(crossing === null ? "dock.up_next" : "next_line.crossing"));
    const next = first ? splitTitle(first).song : t("queue.no_entries");
    write(strong, !named ? t("dock.ready") : crossing === null ? next : named.song);
    write(duration, track && crossing === null && first?.duration ? clock(first.duration) : "");
    if (track) picture(deckThumb, track, true);
    write(song, named?.song ?? "");
    write(artist, named?.artist ?? "");
    const done = crossing === null ? null : transition?.done;
    const coming = transition?.coming?.at ? comingIn(mirror) : null;
    const plan = done ?? coming;
    const kind = plan ? t(plan.beat ? "hero.sync" : "hero.fade") : "";
    const bpm = done ? beatTempo(done) : coming?.bpm;
    const tempo = bpm ? t("hero.bpm", { bpm: bpmText(bpm) }) : "";
    for (const tag of tags) {
      write(tag.kind, kind);
      write(tag.tempo, tempo);
    }
    tick();
    autoplay.setAttribute("aria-pressed", String(Boolean(similar?.on)));
    write(count, t("dock.queue", { n: queue?.items.length ?? 0 }));
    const away = Boolean(track) && heroGone && crossing === null;
    if (away === root.hasAttribute("data-hero-gone")) return;
    const held = document.activeElement;
    root.toggleAttribute("data-hero-gone", away);
    if (held === (away ? nextUp : onDeck)) (away ? onDeck : nextUp).focus({ preventScroll: true });
  }

  write(part(".autoplay span"), t("dock.similar"));
  autoplay.title = t("dock.similar_title");
  autoplay.addEventListener("click", () => told(send("autoplay", { on: !mirror.state.autoplay?.on })));
  onDeck.title = t("dock.back_to_top");
  const backToHero = () => hero.scrollIntoView({ block: "start", behavior: scrollBehavior() });
  onDeck.addEventListener("click", backToHero);
  nextUp.addEventListener("click", (event) => {
    if (!heroGone || !root.hasAttribute("data-crossing")) return;
    event.preventDefault();
    backToHero();
  });
  const sight = new IntersectionObserver((seen) => {
    for (const { isIntersecting, boundingClientRect } of seen) heroGone = !isIntersecting && boundingClientRect.height > 0;
    draw();
  });
  new ResizeObserver(() => {
    sight.unobserve(hero);
    sight.observe(hero);
  }).observe(hero);
  mirror.subscribe(draw);
  mirror.hear(tick);
  draw();
  const opener = /** @type {HTMLButtonElement} */ (partOf(root, ".queue"));
  return { opener, nextUp: /** @type {HTMLButtonElement} */ (nextUp) };
}
