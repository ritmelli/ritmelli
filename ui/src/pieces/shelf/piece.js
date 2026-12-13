import { notice, noticeDone } from "../../notice.js";
import { paint } from "../../pixel/engine.js";
import { woodenBox } from "../../pixel/sheets/quick.js";
import { said } from "../../texts.js";
import { cover } from "../cover.js";
import { covered, openModal } from "../overlay.js";
import { noticeQueued } from "../queue/queued.js";
import { splitTitle } from "../title.js";
import { dragToDeck } from "./drag.js";

/** @import { Commands, LibraryDownload, LibraryRecord } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const QUICK_SECONDS = 15;
const QUICK_MOST_SECONDS = 120;
const RESUME_PAST_SECONDS = 5;
const RESUME_BEFORE_END_SECONDS = 10;
const RESUME_CARDS = 12;
const KEYS = 9;
const END_SLOP = 2;
const STEP_MIN = 120;
const STEP_SHARE = 0.8;
const HOP_PX = 6;
const HOP_MS = 300;
const PAGE_SIZE = 9;
const PAGE_COLUMNS = 3;
const HOLD_MS = 450;
const HOLD_MOVE_PX = 8;
const CONTEXT_GUARD_MS = 800;
const CLICK_GUARD_MS = 400;
const SHELF_FILE = "library/shelf.json";
const ARROW_LEFT = '<svg viewBox="0 0 5 7" width="10" height="14" shape-rendering="crispEdges" aria-hidden="true"><path fill="currentColor" d="M3 0h2v1h-2zM2 1h2v1h-2zM1 2h2v1h-2zM0 3h2v1h-2zM1 4h2v1h-2zM2 5h2v1h-2zM3 6h2v1h-2z"/></svg>';
const ARROW_RIGHT = '<svg viewBox="0 0 5 7" width="10" height="14" shape-rendering="crispEdges" aria-hidden="true"><path fill="currentColor" d="M0 0h2v1h-2zM1 1h2v1h-2zM2 2h2v1h-2zM3 3h2v1h-2zM2 4h2v1h-2zM1 5h2v1h-2zM0 6h2v1h-2z"/></svg>';

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const twoDeck = matchMedia("(min-width: 1400px) and (min-aspect-ratio: 20/19)");
const sheet = new URL("piece.css", import.meta.url).href;
document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: sheet }));

/** @param {number} seconds */
function clock(seconds) {
  const whole = Math.floor(seconds);
  const minutes = `${Math.floor(whole / 60) % 60}:${String(whole % 60).padStart(2, "0")}`;
  return whole < 3600 ? minutes : `${Math.floor(whole / 3600)}:${minutes.padStart(5, "0")}`;
}

/** @param {LibraryRecord} record */
function short(record) {
  return (record.duration || Infinity) <= QUICK_SECONDS;
}

/** @param {LibraryRecord} record */
function quick(record) {
  return record.quick || short(record);
}

/**
 * @param {LibraryRecord} record
 * @returns {record is LibraryRecord & {readonly duration: number}}
 */
function stopped(record) {
  return record.last_position > RESUME_PAST_SECONDS && (record.duration ?? 0) - record.last_position > RESUME_BEFORE_END_SECONDS;
}

/** @param {LibraryRecord} record */
function shelfCover(record) {
  return cover({ ...record, ref: `shelf:${record.id}` }, false);
}

/**
 * @template {keyof HTMLElementTagNameMap} Tag
 * @param {Tag} tag
 * @param {string} name
 * @param {string} [text]
 */
function made(tag, name, text = "") {
  return Object.assign(document.createElement(tag), { className: name, textContent: text });
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  root.innerHTML = `<div class="unread" role="status"></div>
<section class="quick"><h2>${t("shelf.quick")}</h2><p class="count"></p><div class="sounds"></div></section>
<h2>${t("shelf.title")}</h2><p class="count"></p><ul class="records"></ul><div class="dots" aria-hidden="true" hidden></div>
<button type="button" class="arrow prev" aria-label="${t("shelf.prev")}" title="${t("shelf.prev")}">${ARROW_LEFT}</button>
<button type="button" class="arrow next" aria-label="${t("shelf.next")}" title="${t("shelf.next")}">${ARROW_RIGHT}</button>
<p class="empty"><strong>${t("shelf.empty")}</strong> ${t("shelf.empty_hint")}</p>
<section class="continue"><h2>${t("shelf.continue_listening")}</h2><div class="cards"></div></section>
<div class="menu" popover><button class="resume"></button><button class="next">${t("shelf.play_next")}</button>
<button class="enqueue">${t("shelf.add_to_queue")}</button><button class="quick-sounds"></button>
<button class="rename">${t("shelf.rename")}</button><button class="youtube">${t("shelf.open_youtube")}</button>
<button class="delete">${t("shelf.delete")}</button></div>
<dialog aria-labelledby="shelf-rename-title"><form method="dialog"><h2 id="shelf-rename-title">${t("shelf.rename_title")}</h2>
<label>${t("shelf.rename_label")} <input></label>
<p><button type="button">${t("shelf.cancel")}</button> <button value="save">${t("shelf.save_name")}</button></p>
</form></dialog>
<dialog aria-labelledby="shelf-delete-title"><form method="dialog"><h2 id="shelf-delete-title"></h2><p>${t("shelf.delete_text")}</p>
<p><button>${t("shelf.cancel")}</button> <button class="delete" value="delete">${t("shelf.delete")}</button></p>
</form></dialog>`;
  /** @param {string} name */
  const part = (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`));
  const [unread, quickSounds, sounds, continueListening, cards, records, dots, empty, menu] =
    ["unread", "quick", "sounds", "continue", "cards", "records", "dots", "empty", "menu"].map(part);
  const onDesk = Boolean(root.closest(".desk"));
  const prev = /** @type {HTMLButtonElement} */ (root.querySelector(".prev"));
  const next = /** @type {HTMLButtonElement} */ (root.querySelector(".next"));
  const [soundCount, recordCount] = root.querySelectorAll(".count");
  const [toResume, toPlayNext, toQueue, toQuick, toRename, toYoutube, toDelete] = menu.querySelectorAll("button");
  const [renaming, deleting] = root.querySelectorAll("dialog");
  const [cancel] = renaming.querySelectorAll("button");
  const [field] = renaming.querySelectorAll("input");
  const [question] = deleting.querySelectorAll("h2");
  /** @type {readonly LibraryRecord[]} */
  let shelf = [];
  /** @type {string[]} */
  const order = [];
  let drawn = "";
  let labelsDrawn = "";
  /** @type {HTMLLIElement[]} */
  let downloadItems = [];
  let downloadsDrawn = "";
  /** @type {HTMLButtonElement | null} */
  let opener = null;

  /**
   * @template {keyof Commands} Name
   * @param {Name} name
   * @param {Commands[Name]["args"]} args
   * @param {string} [done]
   */
  async function ask(name, args, done = "") {
    const reply = await send(name, args);
    if (!reply.ok) notice(reply.error);
    else if (done) noticeDone(done);
  }

  /**
   * @param {LibraryRecord} each
   * @param {boolean} next
   */
  async function enqueue(each, next) {
    noticeQueued(await send("enqueue", { id: each.id, next }), each.title, next, { t });
  }

  /**
   * @param {number} n
   * @param {string} one
   * @param {string} many
   */
  function counted(n, one, many) {
    return t(n === 1 ? one : many, { n: n.toLocaleString(document.documentElement.lang) });
  }

  /**
   * A control of a record after the shelf is drawn again: in that record, or in the one now in its place.
   * @param {string} id
   * @param {number} at
   * @param {string} control
   */
  function again(id, at, control) {
    const same = records.querySelector(`li[data-id="${CSS.escape(id)}"]`);
    const near = same ?? records.children[Math.min(at, shelf.length - 1)];
    return /** @type {HTMLElement | null | undefined} */ (near?.querySelector(control));
  }

  /** @param {LibraryRecord} each */
  function opened(each) {
    const at = shelf.indexOf(each);
    const more = () => again(each.id, at, ".more");
    toResume.hidden = each.last_position <= RESUME_PAST_SECONDS;
    toResume.textContent = t("shelf.resume_from", { time: clock(each.last_position) });
    toResume.onclick = () => ask("play", { id: each.id, resume: true });
    toPlayNext.onclick = () => enqueue(each, true);
    toQueue.onclick = () => enqueue(each, false);
    toQuick.hidden = short(each);
    toQuick.textContent = t(each.quick ? "shelf.remove_quick" : "shelf.add_quick");
    toQuick.onclick = () => {
      ask("edit", { id: each.id, quick: !each.quick }, t(each.quick ? "shelf.quick_removed" : "shelf.quick_added"));
    };
    toYoutube.hidden = !each.youtube_id;
    toYoutube.onclick = () => window.open(`https://www.youtube.com/watch?v=${each.youtube_id}`, "_blank", "noopener");
    toRename.onclick = () => {
      field.value = each.title;
      renaming.onclose = () => {
        const title = field.value.trim();
        if (renaming.returnValue === "save" && title && title !== each.title) {
          ask("edit", { id: each.id, title }, t("shelf.renamed"));
        }
      };
      renaming.returnValue = "";
      openModal(renaming, more);
      field.select();
    };
    toDelete.onclick = () => {
      question.textContent = t("shelf.delete_title", { title: each.title });
      deleting.onclose = () => {
        if (deleting.returnValue === "delete") ask("delete", { id: each.id }, t("shelf.deleted"));
      };
      deleting.returnValue = "";
      openModal(deleting, more);
    };
  }

  /** @param {LibraryRecord} each */
  function tagText(each) {
    const { song, artist } = splitTitle(each, t("shelf.untitled"));
    const time = each.duration ? clock(each.duration) : "";
    return { song, about: [artist, time].filter(Boolean).join(" · "), time };
  }

  /**
   * @param {LibraryRecord} each
   * @param {number} index
   */
  function record(each, index) {
    const li = document.createElement("li");
    li.dataset.id = each.id;
    const play = made("button", "play");
    play.setAttribute("aria-label", t("shelf.play_from_start", { title: each.title }));
    play.title = each.title;
    play.addEventListener("click", () => {
      ask("play", { id: each.id });
      if (twoDeck.matches && root.closest(".desk") && !reducedMotion.matches) {
        li.animate(
          [{ transform: "translateY(0)" }, { transform: `translateY(-${HOP_PX}px)`, offset: 0.35 }, { transform: "translateY(0)" }],
          { duration: HOP_MS, easing: "ease-out" },
        );
      }
    });
    play.append(shelfCover(each));
    const tag = made("span", "tag");
    if (index < KEYS) {
      const key = made("kbd", "key", String(index + 1));
      key.title = t("shelf.key_hint", { n: index + 1 });
      tag.append(key);
    }
    const { song, about, time } = tagText(each);
    tag.append(
      made("span", "title", each.title),
      made("span", "song", song),
      made("span", "about", about),
      made("span", "time", time),
      made("span", "on-deck", t("shelf.on_deck")),
    );
    play.append(tag);
    const more = made("button", "more", "⋯");
    more.setAttribute("aria-label", t("shelf.more", { title: each.title }));
    more.setAttribute("aria-expanded", "false");
    more.popoverTargetElement = menu;
    more.addEventListener("click", () => {
      if (opener !== more) {
        opener?.setAttribute("aria-expanded", "false");
        menu.hidePopover();
      }
      opener = more;
      opened(each);
    });
    li.append(play, more);
    return li;
  }

  /** @param {LibraryRecord & {readonly duration: number}} each */
  function card(each) {
    const time = clock(each.last_position);
    const button = made("button", "card");
    button.setAttribute("aria-label", t("shelf.resume_from_item", { time, title: each.title }));
    button.addEventListener("click", () => ask("play", { id: each.id, resume: true }));
    const played = made("span", "played");
    played.style.setProperty("--played", String(each.last_position / each.duration));
    button.append(shelfCover(each), played, made("span", "title", each.title), made("span", "from", t("shelf.resume_from", { time })));
    return button;
  }

  /** @param {LibraryRecord} each */
  function sound(each) {
    const button = Object.assign(made("button", "sound"), { value: each.id });
    button.setAttribute("aria-label", t("shelf.play_over", { title: each.title }));
    button.addEventListener("click", () => ask("play", { id: each.id, on_top: true }));
    const time = each.duration ? clock(Math.min(each.duration, QUICK_MOST_SECONDS)) : "";
    if (root.closest(".desk")) button.title = time ? `${each.title} (${time})` : each.title;
    button.append(made("span", "lamp"), made("span", "title", each.title), made("span", "time", time));
    return button;
  }

  /** @param {LibraryDownload} each */
  function download(each) {
    const li = made("li", "download");
    const sleeve = made("span", "sleeve");
    sleeve.append(made("span", "hole"));
    const tag = made("span", "tag");
    tag.append(Object.assign(made("span", "title", each.label), { title: each.label }));
    if (each.error) {
      const target = each.id.replace(/^youtube:/, "");
      const retry = made("button", "retry", t("shelf.retry"));
      retry.addEventListener("click", () => ask("save", { query: target, title: each.label }, t("save.started")));
      const failed = said(each.error);
      tag.append(Object.assign(made("p", "error", failed), { title: failed }), retry);
    }
    li.append(sleeve, tag);
    return li;
  }

  /** @param {string} file */
  function warning(file) {
    return made("p", "", t(file === SHELF_FILE ? "shelf.read_only" : "shelf.unread", { file }));
  }

  /** @param {readonly LibraryRecord[]} given */
  function ordered(given) {
    const placed = new Set(order);
    const most = placed.size ? given : [...given].sort((a, b) => b.plays - a.plays || a.added.localeCompare(b.added));
    order.push(...most.map((each) => each.id).filter((id) => !placed.has(id)));
    const byId = new Map(given.map((each) => [each.id, each]));
    return order.flatMap((id) => byId.get(id) ?? []);
  }

  function syncArrows() {
    const max = records.scrollWidth - records.clientWidth;
    const atStart = records.scrollLeft <= END_SLOP;
    const atEnd = records.scrollLeft >= max - END_SLOP;
    const focused = document.activeElement;
    if (prev.disabled !== atStart) prev.disabled = atStart;
    if (next.disabled !== atEnd) next.disabled = atEnd;
    if (focused === prev && atStart) (atEnd ? records.querySelector("button") : next)?.focus();
    if (focused === next && atEnd) (atStart ? records.querySelector("button") : prev)?.focus();
  }

  function markPage() {
    if (dots.hidden) return;
    const limit = records.scrollWidth - records.clientWidth;
    const origin = records.getBoundingClientRect().left - records.scrollLeft;
    let current = 0;
    let nearest = Infinity;
    records.querySelectorAll(":scope > li.page").forEach((page, at) => {
      const stop = Math.min(limit, page.getBoundingClientRect().left - origin);
      const distance = Math.abs(records.scrollLeft - stop);
      if (distance < nearest) {
        nearest = distance;
        current = at;
      }
    });
    [...dots.children].forEach((dot, at) => dot.classList.toggle("here", at === current));
  }

  function paginate() {
    const items = [...records.children];
    items.forEach((li, at) => {
      const item = /** @type {HTMLLIElement} */ (li);
      item.style.setProperty("--column", String(Math.floor(at / PAGE_SIZE) * PAGE_COLUMNS + (at % PAGE_COLUMNS) + 1));
      item.style.setProperty("--row", String(Math.floor((at % PAGE_SIZE) / PAGE_COLUMNS) + 1));
      item.classList.toggle("page", at % PAGE_SIZE === 0);
    });
    const pages = Math.ceil(items.length / PAGE_SIZE);
    dots.hidden = pages < 2;
    if (dots.childElementCount !== pages) {
      dots.replaceChildren(...Array.from({ length: pages }, () => document.createElement("span")));
    }
    markPage();
  }

  function draw() {
    shelf = ordered(mirror.state.library?.shelf ?? []);
    const files = mirror.state.library?.unread ?? [];
    const fields = shelf.map((each) => [each.id, each.title, each.duration, each.quick, each.last_position, each.thumb]);
    const shown = JSON.stringify([fields, files]);
    const labels = JSON.stringify(shelf.map((each) => [each.channel, each.album_title, each.album_artist]));
    const downloads = (mirror.state.library?.downloads ?? []).filter((each) => each.status !== "done");
    const downloadsShown = JSON.stringify(downloads.map(({ id, label, status, error }) => [id, label, status, error]));
    let changed = false;
    if (downloadsShown !== downloadsDrawn) {
      downloadsDrawn = downloadsShown;
      for (const li of downloadItems) li.remove();
      downloadItems = downloads.map(download);
      records.append(...downloadItems);
      changed = true;
    }
    downloads.forEach((each, at) => downloadItems[at].style.setProperty("--progress", `${Math.round(each.progress * 100)}%`));
    if (shown !== drawn) {
      drawn = shown;
      labelsDrawn = labels;
      menu.hidePopover();
      const kept = records.contains(document.activeElement) ? document.activeElement?.closest("li[data-id]") : null;
      const part = document.activeElement?.matches(".more") ? ".more" : ".play";
      const at = kept ? [...records.children].indexOf(kept) : -1;
      records.replaceChildren(...shelf.map(record), ...downloadItems);
      if (kept) again(kept.getAttribute("data-id") ?? "", at, part)?.focus({ preventScroll: true });
      syncDrag();
      cards.replaceChildren(...shelf.filter(stopped).slice(0, RESUME_CARDS).map(card));
      sounds.replaceChildren(...shelf.filter(quick).map(sound));
      soundCount.textContent = counted(sounds.childElementCount, "shelf.sound_count_one", "shelf.sound_count");
      recordCount.textContent = counted(shelf.length, "shelf.record_count_one", "shelf.record_count");
      unread.replaceChildren(...files.map(warning));
      unread.hidden = !files.length;
      changed = true;
    } else if (labels !== labelsDrawn) {
      labelsDrawn = labels;
      shelf.forEach((each, at) => {
        const li = records.children[at];
        const { song, about } = tagText(each);
        /** @type {HTMLElement} */ (li.querySelector(".song")).textContent = song;
        /** @type {HTMLElement} */ (li.querySelector(".about")).textContent = about;
      });
    }
    if (changed && !onDesk) paginate();
    quickSounds.hidden = !sounds.childElementCount;
    continueListening.hidden = !cards.childElementCount;
    empty.hidden = mirror.rev < 0 || records.childElementCount > 0;
    const deck = mirror.state.playback;
    for (const li of records.querySelectorAll("li")) {
      li.toggleAttribute("data-on-deck", deck?.track?.ref === `shelf:${li.dataset.id}`);
    }
    const onTop = new Set(deck?.on_top.map((each) => each.ref));
    for (const button of sounds.querySelectorAll("button")) {
      button.toggleAttribute("data-playing", onTop.has(`shelf:${button.value}`));
    }
    if (root.closest(".desk")) paint(quickSounds, woodenBox(quickSounds));
    syncArrows();
  }

  cancel.addEventListener("click", () => renaming.close());
  menu.addEventListener("click", () => menu.hidePopover());
  menu.addEventListener("toggle", () => {
    if (!opener) return;
    const open = menu.matches(":popover-open");
    opener.setAttribute("aria-expanded", String(open));
    if (!open) opener = null;
  });
  sounds.addEventListener("scroll", () => {
    if (quickSounds.querySelector(":scope > canvas")) paint(quickSounds, woodenBox(quickSounds));
  });
  for (const [arrow, side] of /** @type {const} */ ([[prev, -1], [next, 1]])) {
    arrow.addEventListener("click", () => {
      records.scrollBy({
        left: side * Math.max(STEP_MIN, records.clientWidth * STEP_SHARE),
        behavior: reducedMotion.matches ? "auto" : "smooth",
      });
    });
  }
  records.addEventListener("scroll", syncArrows, { passive: true });
  new ResizeObserver(syncArrows).observe(records);
  document.addEventListener("keydown", (event) => {
    const each = /^[1-9]$/.test(event.key) ? shelf[Number(event.key) - 1] : undefined;
    const held = event.ctrlKey || event.altKey || event.metaKey;
    if (!each || held || covered(event.target)) return;
    event.preventDefault();
    ask("play", { id: each.id });
  });
  /** @param {string} id */
  function openMenu(id) {
    const current = shelf.find((each) => each.id === id);
    const more = records.querySelector(`li[data-id="${CSS.escape(id)}"] .more`);
    if (!current || !(more instanceof HTMLButtonElement)) return;
    opener?.setAttribute("aria-expanded", "false");
    menu.hidePopover();
    opener = more;
    opened(current);
    menu.showPopover({ source: more });
    more.setAttribute("aria-expanded", "true");
  }

  const syncDrag = dragToDeck(root, records, {
    record: (id) => shelf.find((each) => each.id === id),
    play: (each) => ask("play", { id: each.id }),
    playNext: (each) => enqueue(each, true),
    openMenu,
    mirror,
    t,
  });
  if (!onDesk) {
    records.addEventListener("scroll", () => requestAnimationFrame(markPage), { passive: true });
    /** @type {{id: number, recordId: string, x: number, y: number, ready: boolean, timer: number} | null} */
    let hold = null;
    let touchedAt = 0;
    let suppressClick = false;
    let suppressTimer = 0;

    /** @param {NonNullable<typeof hold>} active */
    function cancelHold(active) {
      clearTimeout(active.timer);
      hold = null;
    }

    records.addEventListener("click", (event) => {
      if (!suppressClick) return;
      suppressClick = false;
      clearTimeout(suppressTimer);
      event.preventDefault();
      event.stopImmediatePropagation();
    }, true);

    records.addEventListener("pointerdown", (event) => {
      suppressClick = false;
      clearTimeout(suppressTimer);
      if (hold || event.pointerType === "mouse" || event.button !== 0 || !event.isPrimary) return;
      const recordId = event.target instanceof Element ? event.target.closest(".play")?.closest("li[data-id]")?.getAttribute("data-id") : null;
      if (!recordId) return;
      const active = { id: event.pointerId, recordId, x: event.clientX, y: event.clientY, ready: false, timer: 0 };
      active.timer = setTimeout(() => { active.ready = true; }, HOLD_MS);
      hold = active;
    });

    addEventListener("pointermove", (event) => {
      if (!hold || event.pointerId !== hold.id) return;
      if (Math.hypot(event.clientX - hold.x, event.clientY - hold.y) > HOLD_MOVE_PX) cancelHold(hold);
    });

    addEventListener("pointerup", (event) => {
      if (!hold || event.pointerId !== hold.id) return;
      const { recordId, ready } = hold;
      cancelHold(hold);
      if (!ready) return;
      touchedAt = Date.now();
      suppressClick = true;
      suppressTimer = setTimeout(() => { suppressClick = false; }, CLICK_GUARD_MS);
      setTimeout(() => openMenu(recordId), 0);
    });

    addEventListener("pointercancel", (event) => {
      if (hold?.id === event.pointerId) cancelHold(hold);
    });

    records.addEventListener("contextmenu", (event) => {
      const recordId = event.target instanceof Element ? event.target.closest(".play")?.closest("li[data-id]")?.getAttribute("data-id") : null;
      if (!recordId) return;
      event.preventDefault();
      if (hold || Date.now() - touchedAt < CONTEXT_GUARD_MS) return;
      openMenu(recordId);
    });
  }
  mirror.subscribe(draw);
  draw();
}
