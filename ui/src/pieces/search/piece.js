import { notice, noticeDone } from "../../notice.js";
import { alone, ofPress } from "../../presses.js";
import { NO_REPLY } from "../../send.js";
import { said } from "../../texts.js";
import { popBack, pushBack } from "../back.js";
import { cover } from "../cover.js";
import { icon } from "../icons.js";
import { pastedVideo } from "../link.js";
import { covered, onEscape } from "../overlay.js";
import { pressUnderFinger } from "../press.js";
import { noticeQueued } from "../queue/queued.js";
import { quick, short } from "../quick/piece.js";
import { refract } from "../refraction.js";
import { downloadOf, paintSave, pressSave, saveButton, saveLook, videoOf } from "../save/button.js";
import { seen } from "../seen.js";
import "../sheen.js";
import { askRecordMenu, HAS_MENU } from "../shelf/menu.js";
import { tempoText } from "../tempo.js";
import { splitTitle } from "../title.js";

/** @import { LibraryRecord, Message } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */
/**
 * @typedef {{ref: string, title: string, duration: number | null, channel: string | null, thumb: string | null}} Hit
 */
/**
 * @typedef {{text: string, link: string | null, hits: readonly Hit[], busy: boolean, failed: Message | null, asked: number,
 *   dry: number, more: boolean, stuck: boolean, end: boolean}} Looked
 */

const MOST_TAPS = 10;
const PAUSE_MS = 600;
const FEWEST = 3;
const PAGE = 20;
const LAST = 200;
const DRY = 2;
const PASTED = /^https?:\/\/|youtu\.be\/|youtube\.com\//i;
const RATE_LIMIT = /429|too many/i;
const TOUCH = matchMedia("(pointer: coarse)");
const COMPACT = matchMedia("(max-width: 999.98px)");
const STROKE = 'fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"';
const QUEUE = `<svg viewBox="0 0 24 24" ${STROKE} aria-hidden="true">
<path d="M4 6.5h12M4 11.5h12M4 16.5h7M17.5 13.5v7M14 17h7"/></svg>`;
const PLACE = `<button class="pill" type="button">${icon("search")}<span class="wide"></span><span class="short"></span>
<kbd>Ctrl+K</kbd><span class="badge" hidden>${icon("wifi-off")}<span></span></span></button><div class="overlay">
<form role="search">
<input type="search" autocomplete="off" enterkeyhint="search" spellcheck="false"><button class="magnifier" type="submit">
${icon("search")}</button><button class="clear" type="button">
<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8.6 8.6l6.8 6.8M15.4 8.6l-6.8 6.8" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg></button>
<button class="esc" type="button">Esc</button></form><button class="cancel" type="button" hidden></button>
<div class="found" hidden><h2 class="sr"></h2>
<p class="status" role="status"></p><p class="error" role="alert"></p>
<div class="roll"><h3 class="group" hidden></h3><ul></ul><p class="more" aria-live="polite" tabindex="-1"></p>
<div class="shelf" hidden><h3 class="group"></h3><ul></ul></div></div></div></div>`;
const SHELF_HITS = 5;

/** @param {string} text */
const folded = (text) => text.normalize("NFD").replace(/\p{M}/gu, "").toLowerCase();

/** @param {string} text */
const unpunctuated = (text) => text.replace(/[^\p{L}\p{N}\s]/gu, "");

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
  const video = pastedVideo(link);
  const thumb = video ? `https://i.ytimg.com/vi/${video}/mqdefault.jpg` : null;
  return { ref: `youtube:${video ?? link}`, title: link, duration: null, channel: null, thumb };
}

/**
 * Whether a click on `target` plays the line of a result: a line that can play is a button.
 * @param {EventTarget | null} target
 */
export function playsLine(target) {
  return target instanceof Element && Boolean(target.closest("button.line"));
}

/**
 * Whether a click on `target` is on Cancel.
 * @param {EventTarget | null} target
 */
export function cancels(target) {
  return target instanceof Element && Boolean(target.closest(".cancel"));
}

/**
 * A tap can click a different result or button if the list moves before release. Match by ref and action so a
 * redraw of the same result keeps its tap. WebKit reports a tap as a mouse click, so remember which pointer lifted.
 * A real mouse needs no check and can click before pointerup while another mouse button is down.
 * @param {HTMLElement} roll
 */
function guardTaps(roll) {
  /** @param {EventTarget | null} target */
  const named = (target) => {
    const at = target instanceof Element ? target : null;
    return { ref: at?.closest("li[data-ref]")?.getAttribute("data-ref"), button: at?.closest("button")?.classList[0] };
  };
  /** @type {Map<number, {event: PointerEvent, on: ReturnType<typeof named>}>} */
  const taps = new Map();
  /** @type {number | undefined} */
  let lifted;
  document.addEventListener("pointerdown", (event) => {
    lifted = undefined;
    if (event.pointerType === "mouse") return;
    taps.set(event.pointerId, { event, on: named(event.target) });
    // Clicks can lag behind later taps, and some gestures never click.
    if (taps.size > MOST_TAPS) taps.delete([...taps.keys()][0]);
  }, true);
  document.addEventListener("pointerup", (event) => {
    lifted = event.pointerId;
  }, true);
  document.addEventListener("pointercancel", (event) => taps.delete(event.pointerId), true);
  document.addEventListener("click", (event) => {
    const id = event.buttons || ["touch", "pen"].includes(event.pointerType) ? event.pointerId : lifted;
    if (id === undefined || !event.detail) return;
    const tap = taps.get(id);
    if (!tap) return;
    taps.delete(id);
    const { target, clientX, clientY } = tap.event;
    if (target === document.documentElement || !roll.contains(/** @type {Node} */ (event.target))) return;
    const { ref, button } = tap.on;
    const clicked = named(ref || button ? event.target : document.elementFromPoint(clientX, clientY));
    const beside = ref && !(button && clicked.button);
    if (clicked.ref === ref && (clicked.button === button || beside)) return;
    event.preventDefault();
    event.stopPropagation();
  }, true);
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
  const [roll, pill, overlay, form, cancel] = [".roll", ".pill", ".overlay", "form", ".cancel"].map(pick);
  const [youtube, shelf, shelfList] = [".roll > .group", ".shelf", ".shelf ul"].map(pick);
  const [wide, kbd, badge] = [".pill .wide", ".pill kbd", ".pill .badge"].map(pick);
  const lit = Boolean(root.closest(".desk"));
  const down = () => Boolean(mirror.state.library?.youtube_down);
  const worded = (/** @type {string} */ part, /** @type {"download" | "check"} */ drawing, /** @type {string} */ key) =>
    `<span class="${part}">${icon(drawing)}${made("span", "", t(key)).outerHTML}</span>`;
  const gauge = '<span class="gauge"><span class="ring" aria-hidden="true"></span><span class="percent"></span></span>';
  const looks = lit
    ? worded("get", "download", "search.result.download") + worded("kept", "check", "search.result.saved") + gauge
    : `<span class="get">${icon("download")}</span>${gauge}<span class="kept">${icon("check")}</span>`;
  const count = made("span", "count");
  const retry = made("button", "retry", t("search.retry"));
  /**
   * One asks for the next page when the end of the YouTube rows shows, the other 600 px before. The early one holds
   * while the desk has records of the shelf under those rows: its page would push them away before a person could
   * click one.
   */
  const watchers = [false, true].map((early) => new IntersectionObserver(
    (entries) => {
      if (early && lit && !shelf.hidden) return;
      if (entries.some((each) => each.isIntersecting)) alone(next);
    },
    { scrollMargin: early ? "0px 0px 600px 0px" : "0px" },
  ));
  /** @type {Looked | null} */
  let looked = null;
  /** @type {readonly Hit[]} */
  let drawn = [];
  let timer = 0;
  let opened = false;
  let pressed = false;
  let shelfDrawn = "[]";
  let tailDrawn = "";
  let pane = document.body.dataset.pane;
  let youtubeDown = false;

  /**
   * Opens the search and gives its field the focus: on the desk, the search over the page; elsewhere, the field in
   * its place. The text it still holds is selected, so typing or pasting replaces it.
   */
  function open() {
    opened = lit;
    show();
    input.focus();
    input.select();
  }

  /** Closes the search over the desk, and gives the focus back to its pill when it was in the search or fell. */
  function shut() {
    const inside = root.contains(document.activeElement) || document.activeElement === document.body;
    opened = false;
    show();
    if (inside) pill.focus();
  }

  function show() {
    overlay.hidden = lit && !opened;
    root.toggleAttribute("data-open", opened);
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

  /**
   * Whether open results hold an entry of history, so a back closes them before their pane: in the Shelf pane of the
   * phone, where they lie over the shelf. In another pane a back closes the pane.
   */
  function holdsEntry() {
    return pane === "shelf";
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
    if (holdsEntry()) pushBack("search", close);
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
      const refs = new Set(now.hits.map((hit) => hit.ref));
      const added = page.filter((hit) => !refs.has(hit.ref));
      now.asked += PAGE;
      now.dry = added.length ? 0 : now.dry + 1;
      now.hits = added.length ? [...now.hits, ...added] : now.hits;
      now.end = !page.length || now.dry >= DRY || now.asked >= LAST;
    }
    draw();
    if (!now.stuck) again();
  }

  function again() {
    for (const watcher of watchers) {
      watcher.disconnect();
      watcher.observe(tail);
    }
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
      const { detail: given = "" } = failed.params;
      const detail = typeof given === "string" ? given : said(given);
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

  /**
   * Cancel shows on the phone: in the pane of the magnifier, and on the Shelf while the field holds text, as the
   * approved prototype shows it there, or while results are open, which stay when the field is emptied, by the × or by
   * hand.
   */
  function showCancel() {
    cancel.hidden = pane !== "search" && (pane !== "shelf" || (!looked && !input.value));
  }

  function draw() {
    found.hidden = !looked;
    showCancel();
    if (!looked) return;
    const { text, link, hits, busy, failed } = looked;
    const youtubeHidden = lit && youtubeDown && !link;
    heading.textContent = link ? t("search.pasted_link") : t("search.results_for", { query: text });
    youtube.hidden = !hits.length || youtubeHidden;
    if (youtubeHidden && [list, tail].some((each) => each.contains(document.activeElement))) input.focus();
    list.hidden = tail.hidden = youtubeHidden;
    drawShelf();
    const none = !youtubeHidden && !busy && !failed && !hits.length && !shelfList.childElementCount;
    status.classList.toggle("none", lit && none);
    status.classList.toggle("youtube-down", youtubeHidden);
    if (youtubeHidden) status.textContent = t("search.youtube_down.group");
    else if (busy) status.replaceChildren(made("span", "lamp"), t("search.searching"));
    else if (lit && none) {
      status.innerHTML = icon("search");
      status.append(made("strong", "", t("search.no_match")), made("small", "", t("search.no_match_hint")));
    } else status.textContent = link ? t("search.link_hint") : none ? t("search.no_results") : "";
    showError(youtubeHidden && failed?.key === "search.failed" ? null : failed);
    drawTail(looked);
    if (hits !== drawn) {
      const grown = drawn.length > 0 && drawn.every((hit, at) => hits[at] === hit);
      const rows = hits.slice(grown ? drawn.length : 0).map((hit) => row(hit, link));
      if (grown) list.append(...rows);
      else list.replaceChildren(...rows);
      drawn = hits;
      if (grown && document.activeElement === tail) {
        rows[0].tabIndex = -1;
        rows[0].focus({ preventScroll: true });
      }
    }
    mark();
  }

  /**
   * The line at the end of the YouTube rows. The page changes only when what the line says does, so a redraw between
   * the press and the release of Try again keeps the click. When Try again leaves with the focus, the line takes it,
   * then the first of the rows that come: Enter does nothing on either, so Enter held down asks once. The line keeps
   * its height while the page Try again asked for loads, so no row moves under a finger, also when it fails again. The
   * row it shares with the shelf heading on the desk has a height of its own, which wins over the kept one.
   * @param {Looked} now
   */
  function drawTail({ hits, more, stuck, end }) {
    const failed = lit && !shelf.hidden ? "search.more_failed_short" : "search.more_failed";
    const key = more ? "search.loading_more" : stuck ? failed : end && hits.length ? "search.end" : "";
    if (key === tailDrawn) return;
    tailDrawn = key;
    tail.style.setProperty("--kept", more && retry.isConnected ? `${tail.offsetHeight}px` : "");
    if (document.activeElement === retry) tail.focus({ preventScroll: true });
    tail.replaceChildren(key && t(key));
    if (more) tail.prepend(made("span", "lamp"));
    if (key === "search.more_failed") tail.append(retry);
  }

  /**
   * The records of the shelf the text finds: first those with the whole text in their title, channel, album title or
   * album artist, then those with each of its words, punctuation aside, in any of the four. Each shows by its song and
   * its artist, as the shelf names it: on the desk the first SHELF_HITS, in a group under the YouTube rows; on the
   * phone in a group over the line of the YouTube search and its rows, so they keep their place as that line comes and
   * goes. In the pane of the magnifier that group holds the first SHELF_HITS too; on the Shelf it holds all of them,
   * and its title tells how many. Tells whether they changed; a focus on a row that leaves goes to the field. The ⋯ of
   * an open menu goes to the new row of its record with its focus, as the shelf writes in it whether the menu is open,
   * and Esc closes the menu from it.
   */
  function drawShelf() {
    const asked = looked && !looked.link ? folded(looked.text) : "";
    const words = unpunctuated(asked).match(/\S+/g) ?? [];
    const whole = [];
    const apart = [];
    for (const each of (asked && mirror.state.library?.shelf) || []) {
      const names = folded([each.title, each.channel, each.album_title, each.album_artist].join("\n"));
      if (names.includes(asked)) whole.push(each);
      else if (words.length) {
        const bare = unpunctuated(names);
        if (words.every((word) => bare.includes(word))) apart.push(each);
      }
    }
    const records = [...whole, ...apart].slice(0, lit || pane === "search" ? SHELF_HITS : undefined);
    const shown = JSON.stringify(records.map((each) => [each.id, each.title, each.channel, each.album_title,
      each.album_artist, each.thumb, each.duration, lit ? null : each.tempo]));
    if (shown === shelfDrawn) return false;
    shelfDrawn = shown;
    const held = shelfList.contains(document.activeElement);
    const opener = /** @type {HTMLElement | null} */ (shelfList.querySelector('.options[aria-expanded="true"]'));
    shelf.hidden = !records.length;
    count.textContent = ` · ${records.length}`;
    shelfList.replaceChildren(...records.map((each) => {
      const { song, artist } = splitTitle(each, t("shelf.untitled"));
      const { id, title, duration, thumb } = each;
      const li = row({ ref: `shelf:${id}`, title: song, duration, channel: artist || null, thumb }, null, title, each);
      if (opener?.dataset.id === id) {
        opener.setAttribute("aria-label", t("search.options", { title }));
        li.querySelector(".options")?.replaceWith(opener);
      }
      return li;
    }));
    if (held && opener?.isConnected) opener.focus({ preventScroll: true });
    else if (held) input.focus();
    return true;
  }

  /**
   * The song a ref plays, by one text for a row, the deck and the queue. A ref of the shelf names its record, whose id
   * is the id of its video. Any other plays its resolved video, or with none the video or link it names, and one that
   * was downloaded gives the id of the record it brought, also after the record is deleted.
   * @param {string} ref
   * @param {string | null} [video]
   */
  function songOf(ref, video) {
    if (ref.startsWith("shelf:")) return ref.slice("shelf:".length);
    const named = video || videoOf(ref);
    const target = pastedVideo(named) ?? named;
    return downloadOf(mirror.state, target)?.record_id ?? target;
  }

  /** A row is on the deck when the deck names its video or its link, or plays its song. */
  function mark() {
    const deck = mirror.state.playback;
    const track = deck?.track;
    const playing = track && songOf(track.ref, track.video);
    for (const save of /** @type {NodeListOf<HTMLButtonElement>} */ (list.querySelectorAll(".save"))) {
      const { video = "", title = "" } = save.dataset;
      const { look: saveState, percent } = saveLook(mirror.state, video);
      const named = lit && saveState === "save" ? () => t("search.result.download_label", { title }) : t;
      paintSave(save, mirror.state, named, looks);
      /** @type {HTMLElement} */ (save.querySelector(".percent")).textContent = `${percent}%`;
      const li = /** @type {HTMLElement} */ (save.parentElement);
      const line = /** @type {HTMLElement} */ (li.querySelector(".line"));
      const from = /** @type {HTMLElement} */ (li.querySelector(".from"));
      const ref = `youtube:${video}`;
      const same = track?.video === video || track?.ref === ref || songOf(ref) === playing;
      const rowStatus = deck && same ? deck.status : "ended";
      const failed = saveState === "retry";
      li.toggleAttribute("data-on-deck", rowStatus !== "ended");
      li.toggleAttribute("data-loading", rowStatus === "loading");
      from.classList.toggle("failed", failed);
      from.textContent = failed ? t("search.result.download_failed") : (li.dataset.from ?? "");
      const play = rowStatus === "ended" ? "search.result.play" : "search.result.play_on_deck";
      line.setAttribute("aria-label", t(play, { title }));
    }
    if (lit) markQueued();
    markQuick();
  }

  /**
   * On the desk, the key of a record is pressed while it is a quick sound, and says under the mouse what a press does. A
   * record short enough to be one by itself keeps it pressed and disabled, as nothing takes it out.
   */
  function markQuick() {
    for (const key of /** @type {NodeListOf<HTMLButtonElement>} */ (shelfList.querySelectorAll(".quick-sounds"))) {
      const record = mirror.state.library?.shelf.find((each) => each.id === key.dataset.id);
      if (!record) continue;
      const on = quick(record);
      key.disabled = short(record);
      key.setAttribute("aria-pressed", String(on));
      key.title = t(key.disabled ? "quick.title" : on ? "shelf.remove_quick" : "shelf.add_quick");
    }
  }

  /** On the desk, + Queue of a row reads Queued, in its name too, while the queue holds its video or its record. */
  function markQueued() {
    const items = mirror.state.queue?.items ?? [];
    for (const queue of /** @type {NodeListOf<HTMLElement>} */ (roll.querySelectorAll(".queue"))) {
      const { ref = "", title = "" } = queue.dataset;
      const song = songOf(ref);
      const same = (/** @type {(typeof items)[number]} */ each) =>
        each.ref === ref || songOf(each.ref, each.video) === song;
      const queued = items.some(same);
      queue.toggleAttribute("data-queued", queued);
      queue.setAttribute("aria-label", t(queued ? "search.result.queued_label" : "search.result.queue", { title }));
    }
  }

  /**
   * @param {Hit} hit
   * @param {string | null} link
   * @param {string} [name] the title in full, for the tooltip and the names a screen reader reads, when the row shows
   *   a shorter one
   * @param {LibraryRecord} [record] the record of the shelf the row shows
   */
  function row(hit, link, name = hit.title, record) {
    const { ref, title, channel, thumb, duration } = hit;
    const video = videoOf(ref);
    const id = ref.startsWith("shelf:") ? ref.slice("shelf:".length) : "";
    const li = document.createElement("li");
    li.dataset.ref = ref;
    const line = made(video || id ? "button" : "div", "line");
    const from = link ? t("search.pasted_link") : (channel ?? t("search.result.no_channel"));
    const words = made("span", "words");
    const sub = made("span", "sub");
    sub.append(made("span", "lamp"), made("span", "from", from));
    words.append(Object.assign(made("span", "title", title), { title: name }), sub);
    line.append(cover({ ref, title: link && !thumb ? from : title, thumb }, false), words);
    if (duration) sub.append(made("span", "time", `· ${clock(duration)}`));
    li.append(line);
    if (!video && !id) return li;
    if (lit) line.append(Object.assign(made("span", "play"), { innerHTML: icon("play") }));
    const about = link ? { url: link } : { youtube_id: video, title, channel, thumb, duration };
    const queue = made("button", "queue");
    if (lit) queue.append(made("span", "add", t("search.result.add")), made("span", "queued", t("search.result.queued")));
    else {
      queue.innerHTML = QUEUE;
      queue.setAttribute("aria-label", t("search.result.queue", { title: name }));
    }
    Object.assign(queue.dataset, { ref, title: name });
    if (id) line.setAttribute("aria-label", t("search.result.play", { title: name }));
    line.addEventListener("click", () => {
      (id ? send("play", { id }) : send("play_now", about)).then(told);
      if (lit) shut();
      else close();
    });
    queue.addEventListener("click", () => {
      send("enqueue", id ? { id } : about).then((reply) => noticeQueued(reply, name, false, { t }));
    });
    if (video) {
      li.dataset.from = from;
      const save = saveButton(video, title);
      if (link) save.dataset.link = link;
      save.addEventListener("click", () => pressSave(save, { send, mirror, t }));
      li.append(save);
    }
    if (record && !lit) li.append(...shelved(record, name, words, sub));
    else if (record) li.append(quickKey(record.id, name));
    li.append(queue);
    return li;
  }

  /**
   * The key that puts a record of the shelf in the quick sounds, or takes it out. Its notice says what the press did,
   * unless a state newer than the reply already says otherwise, as when a reply comes late, after another press.
   * @param {string} id
   * @param {string} name
   */
  function quickKey(id, name) {
    const key = made("button", "quick-sounds");
    key.innerHTML = icon("bolt");
    key.dataset.id = id;
    key.setAttribute("aria-label", `${t("quick.title")}: ${name}`);
    key.addEventListener("click", async () => {
      const add = key.getAttribute("aria-pressed") === "false";
      const reply = await send("edit", { id, quick: add });
      const record = mirror.state.library?.shelf.find((each) => each.id === id);
      if (!reply.ok) notice(reply.error);
      else if (mirror.rev <= reply.rev || record?.quick === add) {
        noticeDone(t(add ? "shelf.quick_added" : "shelf.quick_removed"));
      }
    });
    return key;
  }

  /**
   * On the phone, what a record of the shelf adds to its row, as the approved prototype draws it, for the sheet to show
   * those of the open pane: on the Shelf, its tempo after its channel, Saved under them, and ⋯, which opens its menu,
   * where HAS_MENU; in the pane of the magnifier, which holds no menu, a ✓.
   * @param {LibraryRecord} record
   * @param {string} name
   * @param {HTMLElement} words
   * @param {HTMLElement} sub
   */
  function shelved(record, name, words, sub) {
    const tempo = tempoText(record, t);
    if (tempo) sub.append(made("span", "bpm", `· ${tempo}`));
    const saved = made("span", "on-shelf", t("search.saved"));
    saved.insertAdjacentHTML("afterbegin", icon("check"));
    words.append(saved);
    const options = made("button", "options");
    options.innerHTML = icon("more");
    options.setAttribute("aria-label", t("search.options", { title: name }));
    options.setAttribute("aria-expanded", "false");
    options.dataset.id = record.id;
    options.addEventListener("click", (event) => askRecordMenu(event, options, record.id));
    const tick = made("span", "tick");
    tick.innerHTML = icon("check");
    tick.setAttribute("role", "img");
    tick.setAttribute("aria-label", t("search.saved"));
    return HAS_MENU ? [options, tick] : [tick];
  }

  /** Writes the prompt of the pane, the width and YouTube down in the field, and names the field with the same text. */
  const showPrompt = () => {
    const key = youtubeDown
      ? "search.youtube_down.prompt"
      : pane === "search"
        ? "search.prompt_song"
        : pane === "shelf"
          ? "search.prompt_shelf"
          : COMPACT.matches
            ? "search.prompt_short"
            : "search.prompt";
    const words = t(key);
    input.placeholder = words;
    input.setAttribute("aria-label", words);
  };

  /**
   * While YouTube is down, names the search of the shelf in the field, and in the wide text of the pill of the desk,
   * which the compact window hides; the pill hides Ctrl+K and shows Offline at its end.
   */
  function showDown() {
    youtubeDown = down();
    badge.hidden = !youtubeDown;
    kbd.hidden = youtubeDown;
    wide.textContent = t(youtubeDown ? "search.youtube_down.prompt" : "search.prompt");
    showPrompt();
  }

  COMPACT.addEventListener("change", showPrompt);
  pick(".pill .short").textContent = t("search.pill_short");
  pick(".pill .badge > span").textContent = t("search.youtube_down.badge");
  showDown();
  youtube.textContent = t(lit ? "search.group.youtube" : "search.on_youtube");
  pick(".shelf .group").replaceChildren(t(lit ? "search.group.shelf" : "search.on_shelf"), count);
  if (!lit) roll.prepend(shelf, status, error);
  pill.setAttribute("aria-keyshortcuts", "Control+K");
  cancel.textContent = t("search.cancel");
  const magnifier = pick(".magnifier");
  magnifier.setAttribute("aria-label", t("search.submit"));
  const esc = pick(".esc");
  esc.title = t("search.close");
  if (lit) {
    magnifier.tabIndex = -1;
    pill.classList.add("glass-anchored", "sheen");
    refract(pill, "anchored");
    for (const glass of [form, found]) {
      glass.classList.add("glass-floating");
      refract(glass, "floating");
    }
  }
  show();
  const clear = pick(".clear");
  clear.title = t("search.clear");
  COMPACT.addEventListener("change", () => {
    if (document.activeElement === clear && !seen(clear)) input.focus();
  });
  clear.addEventListener("click", () => {
    clearTimeout(timer);
    input.value = "";
    showCancel();
    input.focus();
  });
  pressUnderFinger(root, ".magnifier, .clear");
  input.addEventListener("input", () => {
    clearTimeout(timer);
    showCancel();
    const text = input.value.trim();
    if (PASTED.test(text)) look(text);
    else if (text.length >= FEWEST) {
      timer = setTimeout(ofPress(() => {
        if (fresh(text)) look(text);
      }), PAUSE_MS);
    }
  });
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    clearTimeout(timer);
    const text = input.value.trim();
    if (TOUCH.matches) input.blur();
    if (!text) input.focus();
    else if (fresh(text)) look(text);
  });
  document.addEventListener("pointerdown", (event) => {
    if (event.pointerType !== "touch" || document.activeElement !== input) return;
    if (!form.contains(/** @type {Node} */ (event.target))) input.blur();
  }, true);
  guardTaps(roll);
  retry.addEventListener("click", next);
  pill.addEventListener("click", open);
  esc.addEventListener("click", shut);
  overlay.addEventListener("pointerdown", (event) => {
    pressed = event.target === overlay;
  });
  overlay.addEventListener("click", (event) => {
    if (pressed && event.target === overlay) shut();
  });
  document.addEventListener("keydown", (event) => {
    const asked = (event.ctrlKey || event.metaKey) && !event.altKey && event.key.toLowerCase() === "k";
    const target = root.contains(/** @type {Node | null} */ (event.target)) ? null : event.target;
    if (!asked || covered(target, "search")) return;
    event.preventDefault();
    open();
  });
  document.addEventListener("ritmelli:open-search", open);
  input.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    if (covered()) event.preventDefault();
    else close();
  });
  onEscape("search", () => (lit ? opened : Boolean(looked) && pane === "shelf"), lit ? shut : () => {
    const inside = root.contains(document.activeElement);
    close();
    if (inside) input.focus();
  });
  /**
   * The phone moves the search between the Shelf pane and the pane of the magnifier. Its field takes the text of the
   * pane, and Cancel shows as the pane asks. Leaving the pane of the magnifier empties the search, as its Cancel does,
   * and coming back to the Shelf with results puts back their entry of history.
   */
  document.addEventListener("ritmelli:pane", (event) => {
    if (pane === "search") close();
    pane = /** @type {CustomEvent<string>} */ (event).detail;
    showPrompt();
    draw();
    if (looked && holdsEntry()) pushBack("search", close);
  });
  cancel.addEventListener("click", close);
  mirror.subscribe(() => {
    const turned = down() !== youtubeDown;
    if (turned) showDown();
    if (turned && lit && !youtubeDown && looked?.failed) look(looked.text);
    else if (turned || drawShelf()) draw();
    else mark();
  });
  return { pill, field: input };
}
