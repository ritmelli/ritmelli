import { told } from "../../notice.js";
import { picture } from "../cover.js";
import { position } from "../deck/air.js";
import { pageKeys } from "../deck/keys.js";
import { transport } from "../deck/transport.js";
import { icon } from "../icons.js";
import { scrollBehavior } from "../motion.js";
import { refract } from "../refraction.js";
import "../sheen.js";
import { splitTitle, splitTrack } from "../title.js";

/** @import { Tools } from "../../main.js" */

const MARKUP = `<div class="buttons">
<button class="previous sheen" type="button">${icon("previous")}</button>
<button class="toggle sheen" type="button">${icon("play")}${icon("pause")}</button>
<button class="next sheen" type="button">${icon("next")}</button>
<button class="repeat sheen" type="button" aria-pressed="false">${icon("repeat")}</button>
</div><span class="divider"></span>
<div class="middle"><button class="next-up sheen" type="button"><span class="thumb"></span><span class="meta"><small></small><strong></strong></span></button>
<button class="on-deck sheen" type="button"><span class="thumb"></span><span class="meta"><strong></strong><small></small><span class="time"></span></span></button></div>
<span class="divider"></span>
<div class="right"><button class="autoplay sheen" type="button" aria-pressed="false"><span></span></button>
<button class="queue sheen" type="button">${icon("queue")}<span></span></button></div>`;

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/**
 * The dock of the desk, the raised glass at one height in every state, as the approved prototype of the glass desk
 * draws it: previous, play or pause, next and repeat; in the middle the first of the queue with its cover, or Ready to
 * play with nothing on the deck, whose click opens the queue; at the right Similar, which turns autoplay on and off,
 * and the button of the queue with its count. With nothing on the deck nor in the history, play plays the first of the
 * queue, or with an empty shelf opens the search. Space does on the whole page what play does, and Esc stops the deck.
 * While a track is on the deck and the column has scrolled `#hero` out of sight, the middle shows that track, with its
 * artist and a thin bar of its time, and its click scrolls back to the hero. The two middles cross-fade, or swap at
 * once with reduced motion, and the one that leaves hands its focus to the other. A hidden hero is never out of sight;
 * the dock reads the hero again each time its box changes size, as when it shows out of sight.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.className = "glass-raised";
  root.innerHTML = MARKUP;
  refract(root, "raised");
  const part = (/** @type {string} */ selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [nextUp, thumb, small, strong, autoplay, count] =
    [".next-up", ".next-up .thumb", ".next-up small", ".next-up strong", ".autoplay", ".queue span"].map(part);
  const [onDeck, deckThumb, song, artist, time] =
    [".on-deck", ".on-deck .thumb", ".on-deck strong", ".on-deck small", ".on-deck .time"].map(part);
  const hero = /** @type {HTMLElement} */ (document.querySelector("#hero"));
  let heroGone = false;
  const buttons = transport(root, { send, mirror, t }, () => {
    const first = mirror.state.queue?.items[0];
    if (first) return { title: t("deck.play"), run: () => told(send("play_queued", { qid: first.qid })) };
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

  function tick() {
    const length = mirror.state.playback?.track?.duration;
    const share = length ? (position(mirror) / length).toFixed(3) : "0";
    if (time.style.getPropertyValue("--f") !== share) time.style.setProperty("--f", share);
  }

  function draw() {
    const { playback, queue, library, autoplay: similar } = mirror.state;
    const [track, first] = [playback?.track, queue?.items[0]];
    buttons.draw();
    const shown = track ? first : undefined;
    if (shown) picture(thumb, shown, true);
    thumb.hidden = !shown;
    write(small, track ? t("dock.up_next") : "");
    write(strong, !track ? t("dock.ready") : first ? splitTitle(first).song : t("queue.no_entries"));
    if (track) {
      picture(deckThumb, track, true);
      const named = splitTrack(track, library);
      write(song, named.song);
      write(artist, named.artist);
    }
    tick();
    autoplay.setAttribute("aria-pressed", String(Boolean(similar?.on)));
    write(count, t("dock.queue", { n: queue?.items.length ?? 0 }));
    const away = Boolean(track) && heroGone;
    if (away === root.hasAttribute("data-hero-gone")) return;
    const held = document.activeElement;
    root.toggleAttribute("data-hero-gone", away);
    if (held === (away ? nextUp : onDeck)) (away ? onDeck : nextUp).focus({ preventScroll: true });
  }

  write(part(".autoplay span"), t("dock.similar"));
  autoplay.title = t("dock.similar_title");
  autoplay.addEventListener("click", () => told(send("autoplay", { on: !mirror.state.autoplay?.on })));
  onDeck.title = t("dock.back_to_top");
  onDeck.addEventListener("click", () => hero.scrollIntoView({ block: "start", behavior: scrollBehavior() }));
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
}
