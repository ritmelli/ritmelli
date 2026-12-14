import { notice } from "../../notice.js";
import { NO_REPLY } from "../../send.js";
import { said } from "../../texts.js";
import { popBack, pushBack } from "../back.js";
import { cover } from "../cover.js";
import { pressUnderFinger } from "../press.js";
import { noticeQueued } from "../queue/queued.js";
import { paintSave, pressSave, saveButton, saveLook, videoOf } from "../save/button.js";

/** @import { Message } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */
/**
 * @typedef {{ref: string, title: string, duration: number | null, channel: string | null, thumb: string | null}} Hit
 */
/**
 * @typedef {{text: string, link: string | null, hits: readonly Hit[], busy: boolean, failed: Message | null, asked: number,
 *   dry: number, more: boolean, stuck: boolean, end: boolean}} Looked
 */

const PAUSE_MS = 600;
const FEWEST = 3;
const PAGE = 20;
const LAST = 200;
const DRY = 2;
const PASTED = /^https?:\/\/|youtu\.be\/|youtube\.com\//i;
const LINK = /(?:v=|youtu\.be\/|shorts\/|embed\/)([A-Za-z0-9_-]{11})/;
const RATE_LIMIT = /429|too many/i;
const TOUCH = matchMedia("(pointer: coarse)");
const NARROW = matchMedia("(max-width: 899.98px)");
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)");
const TWO_DECK = matchMedia("(min-width: 1400px) and (min-aspect-ratio: 20/19)");
const SWALLOW_MS = 500;
const TOUCH_EVENTS = ["touchstart", "touchmove", "touchend"];
const MODAL = "dialog[open], #offline:not([hidden])";
const ESCAPE_BLOCKED = `${MODAL}, :popover-open`;
const OUTSIDE_SKIP = "#notice, :popover-open, .desk > .side-panel";
const STROKE = 'fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"';
const QUEUE = `<svg viewBox="0 0 24 24" ${STROKE} aria-hidden="true">
<path d="M4 6.5h12M4 11.5h12M4 16.5h7M17.5 13.5v7M14 17h7"/></svg>`;
const PLACE = `<form role="search"><button class="back" type="button" hidden>
<svg viewBox="0 0 24 24" ${STROKE} aria-hidden="true"><path d="M19.5 12h-15M11 5.5L4.5 12l6.5 6.5"/></svg></button>
<input type="search" autocomplete="off" enterkeyhint="search" spellcheck="false"><button class="magnifier" type="submit">
<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5"/></svg></button><button class="clear" type="button">
<svg viewBox="0 0 24 24" aria-hidden="true"><mask id="clear-hole"><rect width="24" height="24" fill="#fff"/><path d="M8.6 8.6l6.8 6.8M15.4 8.6l-6.8 6.8" stroke="#000" stroke-width="2.2" stroke-linecap="round"/></mask><circle cx="12" cy="12" r="11" fill="currentColor" mask="url(#clear-hole)"/></svg></button></form>
<div class="found" hidden><header><h2></h2><button class="to-shelf" type="button"></button></header>
<p class="status" role="status"></p><p class="error" role="alert"></p>
<div class="roll"><ul></ul><p class="more" aria-live="polite"></p></div></div>`;

/** @param {number} seconds */
function clock(seconds) {
  const whole = Math.floor(seconds);
  const two = (/** @type {number} */ part) => String(part).padStart(2, "0");
  const [hours, minutes, rest] = [Math.floor(whole / 3600), Math.floor(whole / 60) % 60, whole % 60];
  return hours ? `${hours}:${two(minutes)}:${two(rest)}` : `${minutes}:${two(rest)}`;
}

/**
 * @param {string} tag
 * @param {string} name
 * @param {string} [text]
 */
function made(tag, name, text = "") {
  return Object.assign(document.createElement(tag), { className: name, textContent: text });
}

/**
 * @param {Reply} reply
 */
function told(reply) {
  if (!reply.ok) notice(reply.error);
}

/**
 * @param {string} link
 * @returns {Hit}
 */
function pasted(link) {
  const video = LINK.exec(link)?.[1];
  const thumb = video ? `https://i.ytimg.com/vi/${video}/mqdefault.jpg` : null;
  return { ref: `youtube:${video ?? link}`, title: link, duration: null, channel: null, thumb };
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const style = new URL("piece.css", import.meta.url).href;
  document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: style }));
  root.innerHTML = PLACE;
  const pick = (/** @type {string} */ selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const input = /** @type {HTMLInputElement} */ (pick("input"));
  const [found, heading, status, error, list, tail] = [".found", "h2", ".status", ".error", "ul", ".more"].map(pick);
  const [roll, back, toShelf] = [".roll", ".back", ".to-shelf"].map(pick);
  const watcher = new IntersectionObserver(
    (seen) => {
      if (seen.some((each) => each.isIntersecting)) next();
    },
    { rootMargin: "0px 0px 600px 0px" },
  );
  /** @type {Looked | null} */
  let looked = null;
  /** @type {readonly Hit[]} */
  let drawn = [];
  let timer = 0;
  /** @type {number | null} */
  let swallowed = null;
  let swallowUntil = 0;
  let touchTimer = 0;
  const staged = () => Boolean(root.closest(".desk")) && TWO_DECK.matches;
  const swallowing = () => swallowed !== null && performance.now() < swallowUntil;

  /** @param {Event} event */
  function swallow(event) {
    if (!swallowing() || !event.cancelable || !event.isTrusted) return;
    if (event instanceof MouseEvent && event.type === "click" && !event.detail) return;
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  function watchTouch() {
    const on = (staged() && Boolean(looked)) || swallowing();
    for (const type of TOUCH_EVENTS) {
      if (on) addEventListener(type, swallow, { capture: true, passive: false });
      else removeEventListener(type, swallow, true);
    }
  }

  /**
   * @param {string} text
   * @param {number} start
   * @returns {Promise<readonly Hit[] | Message>}
   */
  async function ask(text, start) {
    const reply = await send("search", { text, count: PAGE, start });
    return reply.ok ? /** @type {{hits: Hit[]}} */ (reply.data).hits : reply.error;
  }

  /** @param {string} text */
  function fresh(text) {
    return !looked || Boolean(looked.link) || looked.text !== text || Boolean(looked.failed);
  }

  /** @param {string} text */
  async function look(text) {
    const link = PASTED.test(text) ? text : null;
    const hits = link ? [pasted(link)] : looked && !looked.link ? looked.hits : [];
    /** @type {Looked} */
    const now = {
      text, link, hits, busy: !link, failed: null, asked: PAGE, dry: 0, more: false, stuck: false, end: false,
    };
    looked = now;
    roll.scrollTop = 0;
    draw();
    if (NARROW.matches) {
      scrollTo({ top: 0, behavior: REDUCED.matches ? "auto" : "smooth" });
      pushBack("search", close);
    }
    if (link) return;
    const first = await ask(text, 0);
    if (looked !== now) return;
    now.busy = false;
    if ("key" in first) now.failed = first;
    else Object.assign(now, { hits: first, end: !first.length });
    draw();
    again();
  }

  async function next() {
    const now = looked;
    if (!now || now.link || now.busy || now.more || now.end || now.failed) return;
    Object.assign(now, { more: true, stuck: false });
    draw();
    const page = await ask(now.text, now.asked);
    if (looked !== now) return;
    Object.assign(now, { more: false, stuck: "key" in page });
    if (!("key" in page)) {
      const seen = new Set(now.hits.map((hit) => hit.ref));
      const added = page.filter((hit) => !seen.has(hit.ref));
      now.asked += PAGE;
      now.dry = added.length ? 0 : now.dry + 1;
      now.hits = added.length ? [...now.hits, ...added] : now.hits;
      now.end = !page.length || now.dry >= DRY || now.asked >= LAST;
    }
    draw();
    if (!now.stuck) again();
  }

  function again() {
    watcher.disconnect();
    watcher.observe(tail);
  }

  function hide() {
    clearTimeout(timer);
    looked = null;
    draw();
    popBack("search");
  }

  function close() {
    input.value = "";
    hide();
  }

  /** @param {Message | null} failed */
  function showError(failed) {
    if (!failed) {
      error.replaceChildren();
    } else if (failed.key === NO_REPLY) {
      error.replaceChildren(made("strong", "", `${t("search.error.offline")} `), t("search.error.offline_hint"));
    } else if (failed.key === "search.failed") {
      const detail = typeof failed.params.detail === "string" ? failed.params.detail : "";
      const hint = t(RATE_LIMIT.test(detail) ? "search.error.rate_limit_hint" : "search.error.youtube_hint");
      error.replaceChildren(
        made("strong", "", `${t("search.error.youtube")} `),
        hint,
        made("small", "detail", t("search.error.detail", { detail })),
      );
    } else {
      error.replaceChildren(made("strong", "", said(failed)));
    }
  }

  function draw() {
    found.hidden = back.hidden = !looked;
    watchTouch();
    if (!looked) return;
    const { text, link, hits, busy, failed, more, stuck, end } = looked;
    heading.title = heading.textContent = link ? t("search.pasted_link") : t("search.results_for", { query: text });
    const empty = failed || hits.length ? "" : t("search.no_results");
    if (busy) status.replaceChildren(made("span", "lamp"), t("search.searching"));
    else status.textContent = link ? t("search.link_hint") : empty;
    showError(failed);
    const over = end && hits.length ? t("search.end") : "";
    if (more) tail.replaceChildren(made("span", "lamp"), t("search.loading_more"));
    else tail.textContent = stuck ? t("search.more_failed") : over;
    if (hits !== drawn) {
      const grown = drawn.length > 0 && drawn.every((hit, at) => hits[at] === hit);
      const rows = hits.slice(grown ? drawn.length : 0).map((hit) => row(hit, link));
      if (grown) list.append(...rows);
      else list.replaceChildren(...rows);
      drawn = hits;
    }
    mark();
  }

  function mark() {
    const deck = mirror.state.playback;
    for (const save of /** @type {NodeListOf<HTMLButtonElement>} */ (list.querySelectorAll(".save"))) {
      paintSave(save, mirror.state, t);
      const { video = "", title = "" } = save.dataset;
      const li = /** @type {HTMLElement} */ (save.parentElement);
      const line = /** @type {HTMLElement} */ (li.querySelector(".line"));
      const from = /** @type {HTMLElement} */ (li.querySelector(".from"));
      const status =
        deck?.track && (deck.track.video === video || deck.track.ref === `youtube:${video}`) ? deck.status : "ended";
      const failed = saveLook(mirror.state, video).look === "retry";
      li.toggleAttribute("data-on-deck", status !== "ended");
      li.toggleAttribute("data-loading", status === "loading");
      from.classList.toggle("failed", failed);
      from.textContent = failed ? t("search.result.download_failed") : (li.dataset.from ?? "");
      const play = status === "ended" ? "search.result.play" : "search.result.play_on_deck";
      line.setAttribute("aria-label", t(play, { title }));
    }
  }

  /**
   * @param {Hit} hit
   * @param {string | null} link
   */
  function row(hit, link) {
    const { ref, title, channel, thumb, duration } = hit;
    const video = videoOf(ref);
    const li = document.createElement("li");
    const line = made(video ? "button" : "div", "line");
    const from = link ? t("search.pasted_link") : (channel ?? t("search.result.no_channel"));
    const words = made("span", "words");
    const sub = made("span", "sub");
    sub.append(made("span", "lamp"), made("span", "from", from));
    words.append(made("span", "title", title), sub);
    line.append(cover({ ref, title: link && !thumb ? from : title, thumb }, false), words);
    if (duration) {
      sub.append(made("span", "time", `· ${clock(duration)}`));
      line.append(made("span", "time", clock(duration)));
    }
    li.append(line);
    if (!video) return li;
    li.dataset.from = from;
    const about = link ? { url: link } : { youtube_id: video, title, channel, thumb, duration };
    const save = saveButton(video, title);
    const queue = made("button", "queue");
    queue.innerHTML = QUEUE;
    queue.setAttribute("aria-label", t("search.result.queue", { title }));
    line.addEventListener("click", () => send("play_now", about).then(told));
    save.addEventListener("click", () => pressSave(save, { send, mirror, t }));
    queue.addEventListener("click", () => {
      send("enqueue", about).then((reply) => noticeQueued(reply, title, false, { t }));
    });
    li.append(save, queue);
    return li;
  }

  const showPrompt = () => {
    input.placeholder = t(NARROW.matches ? "search.prompt_short" : "search.prompt");
  };
  showPrompt();
  NARROW.addEventListener("change", showPrompt);
  input.setAttribute("aria-label", t("search.prompt"));
  back.title = t("search.back_to_shelf");
  toShelf.textContent = t("search.back_to_shelf");
  pick(".magnifier").setAttribute("aria-label", t("search.submit"));
  const clear = pick(".clear");
  clear.title = t("search.clear");
  clear.addEventListener("click", () => {
    clearTimeout(timer);
    input.value = "";
    input.focus();
  });
  pressUnderFinger(root, ".magnifier, .clear");
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const text = input.value.trim();
    if (PASTED.test(text)) look(text);
    else if (text.length >= FEWEST) {
      timer = setTimeout(() => {
        if (fresh(text)) look(text);
      }, PAUSE_MS);
    }
  });
  pick("form").addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(timer);
    const text = input.value.trim();
    if (TOUCH.matches) input.blur();
    if (!text) input.focus();
    else if (fresh(text)) look(text);
  });
  document.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "touch" || document.activeElement !== input) return;
    if (!pick("form").contains(/** @type {Node} */ (event.target))) input.blur();
  }, true);
  addEventListener("pointerdown", (event) => {
    if (!event.isPrimary) return;
    swallowed = null;
    swallowUntil = 0;
    const target = event.target instanceof Element ? event.target : null;
    if (
      event.button !== 0 ||
      !staged() ||
      !looked ||
      document.querySelector(MODAL) ||
      (target && (root.contains(target) || target.closest(OUTSIDE_SKIP)))
    ) {
      return;
    }
    event.preventDefault();
    event.stopImmediatePropagation();
    swallowed = event.pointerId;
    swallowUntil = Infinity;
    input.blur();
    hide();
  }, true);
  for (const type of ["pointerup", "pointercancel"]) {
    addEventListener(type, (event) => {
      if (!(event instanceof PointerEvent) || event.pointerId !== swallowed) return;
      swallowUntil = performance.now() + SWALLOW_MS;
      clearTimeout(touchTimer);
      touchTimer = setTimeout(watchTouch, SWALLOW_MS + 100);
    }, true);
  }
  addEventListener("click", swallow, true);
  addEventListener("contextmenu", swallow, true);
  TWO_DECK.addEventListener("change", watchTouch);
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (root.inert || document.querySelector(ESCAPE_BLOCKED)) {
      event.preventDefault();
      return;
    }
    close();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !looked || root.inert || document.querySelector(ESCAPE_BLOCKED)) return;
    event.stopPropagation();
    const inside = root.contains(document.activeElement);
    if (staged()) {
      event.preventDefault();
      hide();
    } else {
      close();
    }
    if (inside) input.focus();
  }, true);
  back.addEventListener("click", close);
  toShelf.addEventListener("click", () => {
    hide();
    if (!TOUCH.matches) input.focus();
  });
  pressUnderFinger(found, ".to-shelf");
  mirror.subscribe(mark);
}
