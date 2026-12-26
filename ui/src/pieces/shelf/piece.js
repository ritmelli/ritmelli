import { notice, noticeDone, noticeStays } from "../../notice.js";
import { said } from "../../texts.js";
import { counted } from "../counted.js";
import { cover } from "../cover.js";
import { icon, iconOf } from "../icons.js";
import { openMenu, openModal } from "../overlay.js";
import { partOf } from "../part.js";
import { noticeQueued } from "../queue/queued.js";
import { quick, short } from "../quick/piece.js";
import { refract } from "../refraction.js";
import { seen } from "../seen.js";
import { splitTitle } from "../title.js";
import { dragToDock } from "./drag.js";
import { HAS_MENU } from "./menu.js";

/** @import { Commands, LibraryDownload, LibraryRecord } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { IconName } from "../icons.js" */

const RESUME_PAST_SECONDS = 5;
const HOLD_MS = 450;
const HOLD_MOVE_PX = 8;
const CONTEXT_GUARD_MS = 800;
const CLICK_GUARD_MS = 400;
const SHELF_FILE = "library/shelf.json";
/** What the warning says that saves each file. */
const SAVED_BY = { "library/settings.json": "shelf.unsaved_settings", [SHELF_FILE]: "shelf.unsaved_shelf" };
const UNSAVED_NOTICE = "shelf.unsaved_notice";
const AFTER_REPLY_MS = 400;
/** @type {readonly ("" | IconName)[]} */
const SOUND_ICONS = ["", "trumpet", "clap", "smile", "drum", "bell", "trophy", "cricket", "trombone"];
const ORDERS = ["most_played", "recent", "all"];
/** The id of a YouTube video. A record downloaded from another site keeps the id of that site as its youtube_id. */
const VIDEO_ID = /^[A-Za-z0-9_-]{11}$/;

const compact = matchMedia("(max-width: 999.98px)");
const sheet = new URL("piece.css", import.meta.url).href;
document.head.append(Object.assign(document.createElement("link"), { rel: "stylesheet", href: sheet }));

/** @param {number} seconds */
function clock(seconds) {
  const whole = Math.floor(seconds);
  const minutes = `${Math.floor(whole / 60) % 60}:${String(whole % 60).padStart(2, "0")}`;
  return whole < 3600 ? minutes : `${Math.floor(whole / 3600)}:${minutes.padStart(5, "0")}`;
}

/**
 * @param {LibraryRecord} record
 * @param {boolean} [small]
 */
function shelfCover(record, small = false) {
  return cover({ ...record, ref: `shelf:${record.id}` }, small);
}

/**
 * The records in Most played or in Recent. Most played puts the most played first, and a tie to the one that came in
 * first. Recent puts first the record that last counted a listen, then the records with no time of a listen counted,
 * from the newest to the oldest: the ones never played, and the ones played only before the app kept that time.
 * @param {readonly LibraryRecord[]} given
 * @param {string} order
 */
function inOrder(given, order) {
  if (order === "most_played") return [...given].sort((a, b) => b.plays - a.plays || a.added.localeCompare(b.added));
  return [...given].sort((a, b) => (b.played_at ?? "").localeCompare(a.played_at ?? "") || b.added.localeCompare(a.added));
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
 * @param {string} name
 * @param {IconName} drawing
 * @param {string} [text]
 */
function item(name, drawing, text = "") {
  return `<button class="${name}" type="button">${icon(drawing)}<span>${text}</span></button>`;
}

/**
 * Whether a click on `target` plays a record: anywhere on the button that holds its cover, its song and its artist.
 * @param {EventTarget | null} target
 */
export function playsRecord(target) {
  return target instanceof Element && Boolean(target.closest(".records .play"));
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  let order = ORDERS[0];
  const choices = SOUND_ICONS.map((name) => {
    const named = t(`shelf.icon_${name || "default"}`);
    return `<label><input class="sr" type="radio" name="icon" value="${name}" aria-label="${named}">${iconOf(name)}</label>`;
  });
  root.innerHTML = `<div id="shelf-warning" class="glass-floating" role="status">${icon("warning")}<div class="lines"></div></div>
<div class="head"><h2>${t("shelf.title")} <span class="count"></span></h2>
<div class="order" role="group" aria-label="${t("shelf.order")}">${ORDERS.map((name) =>
  `<button type="button" value="${name}" aria-pressed="${name === order}">${t(`shelf.order_${name}`)}</button>`).join("")}</div></div>
<ul class="records"></ul>
<div class="empty"><span class="first-record" aria-hidden="true"><span>${icon("waveform")}</span></span>
<h2>${t("shelf.empty")}</h2><p>${t("shelf.empty_hint")}</p></div>
<div class="menu glass-floating" ${HAS_MENU ? "popover" : "hidden"}><div class="heading"></div><hr>${item("resume", "play")}
${item("now", "play", t("shelf.play_now"))}${item("next", "plus", t("shelf.play_next"))}
${item("enqueue", "queue", t("shelf.add_to_queue"))}<hr>${item("quick-sounds", "bolt")}${item("rename", "edit", t("shelf.rename"))}
${item("youtube", "external", t("shelf.open_youtube"))}<hr>${item("delete", "trash", t("shelf.delete"))}</div>
<dialog class="glass-floating compact" aria-labelledby="shelf-rename-title"><form method="dialog">
<h2 id="shelf-rename-title">${t("shelf.rename_title")}</h2><label>${t("shelf.rename_label")} <input></label>
<label>${t("shelf.short_title_label")} <input></label><fieldset><legend>${t("shelf.icon")}</legend>
${choices.join("")}</fieldset><p><button class="glass-key" type="button">${t("shelf.cancel")}</button> <button class="glass-key" value="save">${t("shelf.save_name")}</button></p>
</form></dialog>
<dialog class="glass-floating compact" aria-labelledby="shelf-delete-title"><form method="dialog"><h2 id="shelf-delete-title"></h2><p>${t("shelf.delete_text")}</p>
<p><button class="glass-key" autofocus>${t("shelf.cancel")}</button> <button class="glass-key delete" value="delete">${t("shelf.delete")}</button></p>
</form></dialog>`;
  /** @param {string} name */
  const part = (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`));
  const [warningLines, recordCount, records, empty, menu, heading, head, orders] =
    ["lines", "count", "records", "empty", "menu", "heading", "head", "order"].map(part);
  const warning = partOf(root, "#shelf-warning");
  refract(warning, "floating");
  const titleRow = /** @type {HTMLElement} */ (recordCount.parentElement);
  const [toResume, toPlayNow, toPlayNext, toQueue, toQuick, toRename, toYoutube, toDelete] = menu.querySelectorAll("button");
  const [resumeText, quickText] = [toResume, toQuick].map((button) => /** @type {HTMLElement} */ (button.lastElementChild));
  const [renaming, deleting] = root.querySelectorAll("dialog");
  const [cancel] = renaming.querySelectorAll("button");
  const [field, shortField, ...picks] = renaming.querySelectorAll("input");
  const [, shortLabel] = renaming.querySelectorAll("label");
  const [icons] = renaming.querySelectorAll("fieldset");
  const [question] = deleting.querySelectorAll("h2");
  for (const glass of [menu, renaming, deleting]) refract(glass, "floating");
  /** @type {readonly LibraryRecord[]} */
  let shelf = [];
  /** @type {string[]} */
  const sequence = [];
  let drawn = "";
  let labelsDrawn = "";
  let warningDrawn = "";
  let unsavedTold = false;
  let tellTimer = 0;
  /** @type {HTMLLIElement[]} */
  let downloadItems = [];
  let downloadsDrawn = "";
  /** @type {HTMLButtonElement | null} */
  let opener = null;
  let menuId = "";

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
   * A control of a record after the shelf is drawn again: in that record or, when it is gone or no id is given, in the
   * one now in its place.
   * @param {string} id
   * @param {number} at
   * @param {string} control
   */
  function again(id, at, control) {
    const same = records.querySelector(`li[data-id="${CSS.escape(id)}"]`);
    const near = same ?? records.children[Math.min(at, shelf.length - 1)];
    return /** @type {HTMLElement | null | undefined} */ (near?.querySelector(control));
  }

  /**
   * The menu of a record: its cover, its title and its artist on top, then what it can do. Rename also gives a quick
   * sound its short title for the phone, which an empty field clears, and its icon. An open menu takes its record again
   * when the cards are drawn again, with the same items, as one that came or went would move the others under the
   * pointer.
   * @param {LibraryRecord} each
   * @param {HTMLButtonElement} from
   */
  function opened(each, from) {
    const at = shelf.indexOf(each);
    const more = () => (records.contains(from) ? again(each.id, at, ".more") : from);
    const { song, artist } = splitTitle(each, t("shelf.untitled"));
    const named = document.createElement("div");
    named.append(made("strong", "", song), made("small", "", artist));
    heading.replaceChildren(shelfCover(each, true), named);
    resumeText.textContent = t("shelf.resume_from", { time: clock(each.last_position) });
    toResume.onclick = () => ask("play", { id: each.id, resume: true });
    toPlayNow.onclick = () => ask("play", { id: each.id });
    toPlayNext.onclick = () => enqueue(each, true);
    toQueue.onclick = () => enqueue(each, false);
    quickText.textContent = t(each.quick ? "shelf.remove_quick" : "shelf.add_quick");
    toQuick.onclick = () => {
      ask("edit", { id: each.id, quick: !each.quick }, t(each.quick ? "shelf.quick_removed" : "shelf.quick_added"));
    };
    toYoutube.onclick = () => window.open(`https://www.youtube.com/watch?v=${each.youtube_id}`, "_blank", "noopener");
    toRename.onclick = () => {
      field.value = each.title;
      shortField.value = each.short_title ?? "";
      shortField.placeholder = each.title;
      shortLabel.hidden = icons.hidden = !quick(each);
      for (const pick of picks) pick.checked = pick.value === (each.icon ?? "");
      renaming.onclose = () => {
        if (renaming.returnValue !== "save") return;
        /** @type {Commands["edit"]["args"]} */
        const args = { id: each.id };
        const title = field.value.trim();
        if (title && title !== each.title) args.title = title;
        const picked = picks.find((pick) => pick.checked)?.value ?? "";
        if (picked !== (each.icon ?? "")) args.icon = picked;
        const shortTitle = shortField.value.trim();
        if (shortTitle !== (each.short_title ?? "")) args.short_title = shortTitle;
        if (Object.keys(args).length > 1) ask("edit", args, t(args.title ? "shelf.renamed" : "shelf.saved"));
      };
      renaming.returnValue = "";
      openModal(renaming, more);
      // The browser keeps where a form was scrolled when its dialog closes.
      renaming.querySelector("form")?.scrollTo(0, 0);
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
  function record(each) {
    const li = made("li", "record");
    li.dataset.id = each.id;
    const play = made("button", "play");
    play.setAttribute("aria-label", t("shelf.play_from_start", { title: each.title }));
    play.title = each.title;
    play.addEventListener("click", () => ask("play", { id: each.id }));
    const dot = made("span", "dot");
    dot.innerHTML = icon("play");
    play.append(shelfCover(each), dot);
    const tag = made("span", "tag");
    const { song, artist } = splitTitle(each, t("shelf.untitled"));
    tag.append(made("span", "title", song), made("span", "artist", artist));
    play.append(tag);
    li.append(play);
    if (!HAS_MENU) return li;
    const more = made("button", "more");
    more.innerHTML = icon("more");
    more.setAttribute("aria-label", t("shelf.more", { title: each.title }));
    more.setAttribute("aria-expanded", "false");
    more.popoverTargetElement = menu;
    more.addEventListener("click", (event) => {
      event.preventDefault();
      showMenu(each.id);
    });
    li.append(more);
    return li;
  }

  /**
   * A download as a card of the grid: the ring of its progress on a cover yet to come, or the sign of its error with
   * the error and Try again.
   * @param {LibraryDownload} each
   */
  function download(each) {
    const li = Object.assign(made("li", "download"), { tabIndex: -1 });
    li.dataset.download = each.id;
    const sleeve = made("span", "sleeve");
    const tag = made("span", "tag");
    tag.append(Object.assign(made("span", "title", each.label), { title: each.label }));
    if (each.error) {
      sleeve.innerHTML = icon("warning");
      const target = each.id.replace(/^youtube:/, "");
      const retry = made("button", "retry", t("shelf.retry"));
      retry.addEventListener("click", () => ask("save", { query: target, title: each.label }, t("save.started")));
      const failed = said(each.error);
      tag.append(Object.assign(made("p", "error", failed), { title: failed }), retry);
    } else {
      const ring = made("span", "percent");
      ring.setAttribute("role", "progressbar");
      ring.setAttribute("aria-label", t("shelf.downloading", { title: each.label }));
      sleeve.append(ring);
    }
    li.append(sleeve, tag);
    return li;
  }

  /**
   * The warning: a line for each file of the shelf that did not open, and one for all the changes not saved, which says
   * for each file behind a change that saves it: a save writes the whole file, and doing the lost change again may send
   * nothing, as a rename to the name on the page does.
   */
  function drawWarning() {
    const { unread = [], unsaved = [] } = mirror.state.library ?? {};
    const lines = unread.map((file) => t(file === SHELF_FILE ? "shelf.read_only" : "shelf.unread", { file }));
    const ways = Object.entries(SAVED_BY).flatMap(([file, key]) => (unsaved.includes(file) ? t(key) : []));
    if (unsaved.length) lines.push([t("shelf.unsaved"), ...ways].join(" "));
    const shown = JSON.stringify(lines);
    if (shown === warningDrawn) return;
    warningDrawn = shown;
    warningLines.replaceChildren(...lines.map((line) => made("p", "", line)));
    warning.hidden = !lines.length;
    if (unsaved.length && !unsavedTold) tellUnsaved();
    unsavedTold = unsaved.length > 0;
  }

  /**
   * Says in a notice that changes were not saved, once as that starts, where the warning is out of view: on another pane
   * of the phone or scrolled away. It waits for the reply of the change, which may come after the state and whose
   * notice, such as the one of a new name, would take its place, and for a notice that has to stay, such as one with
   * Undo, to leave, then for the reply of its key. Failures that start again meanwhile share one wait. A page in the
   * background is told whether the warning is in view only once it shows, and by then a save may work again.
   * @param {boolean} [free]
   */
  function tellUnsaved(free = true) {
    const watch = new IntersectionObserver(([{ intersectionRatio }]) => {
      watch.disconnect();
      const still = mirror.state.library?.unsaved.length;
      if (still && intersectionRatio < 1) notice({ key: UNSAVED_NOTICE, params: {}, text: UNSAVED_NOTICE });
    });
    clearTimeout(tellTimer);
    tellTimer = setTimeout(() => {
      if (noticeStays()) tellUnsaved(false);
      else if (free) watch.observe(warning);
      else tellUnsaved();
    }, AFTER_REPLY_MS);
  }

  /**
   * Puts the More button that opened the menu back on the card of its record, drawn again: the browser ties the open
   * menu to that button, for the Tab key into the menu and for the focus once it closes.
   * @param {LibraryRecord} each
   * @param {HTMLButtonElement} more
   */
  function giveBack(each, more) {
    more.setAttribute("aria-label", t("shelf.more", { title: each.title }));
    again(each.id, 0, ".more")?.replaceWith(more);
  }

  /** @param {string | undefined} id */
  const onDeck = (id) => mirror.state.playback?.track?.ref === `shelf:${id}`;

  /**
   * The records in the shelf order picked. All is the order of the shelf with the record on the deck last, so the hero
   * over the shelf does not show its cover again right above it: it changes when a record comes in or leaves or another
   * track takes the deck. Most played and Recent sort the first records drawn on opening or picking that order.
   * New records go to the end and returning records keep their place. A listen counted moves no record until
   * the next press.
   * @param {readonly LibraryRecord[]} given
   */
  function ordered(given) {
    if (order === "all") return [...given.filter((each) => !onDeck(each.id)), ...given.filter((each) => onDeck(each.id))];
    const placed = new Set(sequence);
    const fresh = placed.size ? given : inOrder(given, order);
    sequence.push(...fresh.map((each) => each.id).filter((id) => !placed.has(id)));
    const byId = new Map(given.map((each) => [each.id, each]));
    return sequence.flatMap((id) => byId.get(id) ?? []);
  }

  function draw() {
    shelf = ordered(mirror.state.library?.shelf ?? []);
    const fields = shelf.map((each) => [each.id, each.title, each.duration, each.last_position, each.thumb]);
    const shown = JSON.stringify(fields);
    const labels = JSON.stringify(shelf.map((each) => [each.channel, each.album_title, each.album_artist]));
    const downloads = (mirror.state.library?.downloads ?? []).filter((each) => each.status !== "done");
    const downloadsShown = JSON.stringify(downloads.map(({ id, label, status, error }) => [id, label, status, error]));
    const held = downloadItems.find((li) => li.contains(document.activeElement))?.dataset.download;
    if (downloadsShown !== downloadsDrawn) {
      downloadsDrawn = downloadsShown;
      for (const li of downloadItems) li.remove();
      downloadItems = downloads.map(download);
      records.append(...downloadItems);
    }
    downloads.forEach((each, at) => {
      const ring = downloadItems[at].querySelector(".percent");
      if (!(ring instanceof HTMLElement)) return;
      const percent = Math.round(each.progress * 100);
      ring.style.setProperty("--progress", `${percent}%`);
      ring.setAttribute("aria-valuenow", String(percent));
      ring.textContent = `${percent}%`;
    });
    if (shown !== drawn) {
      drawn = shown;
      labelsDrawn = labels;
      const inMenu = HAS_MENU && menu.matches(":popover-open") ? shelf.find((each) => each.id === menuId) : undefined;
      if (!inMenu) menu.hidePopover?.();
      const kept = records.contains(document.activeElement) ? document.activeElement?.closest("li[data-id]") : null;
      const control = document.activeElement?.matches(".more") ? ".more" : ".play";
      const at = kept ? [...records.children].indexOf(kept) : -1;
      const id = kept?.getAttribute("data-id") ?? "";
      const moved = !(inMenu && document.activeElement === opener) && order === "all" && kept?.hasAttribute("data-on-deck") !== onDeck(id);
      const onCard = records.contains(opener);
      records.replaceChildren(...shelf.map(record), ...downloadItems);
      if (inMenu && opener) {
        if (onCard) giveBack(inMenu, opener);
        opened(inMenu, opener);
      }
      if (kept) again(moved ? "" : id, at, control)?.focus({ preventScroll: true });
      syncDrag();
      recordCount.textContent = counted(t, shelf.length, "shelf.record_count_one", "shelf.record_count");
      orders.hidden = !shelf.length;
    } else if (labels !== labelsDrawn) {
      labelsDrawn = labels;
      shelf.forEach((each, at) => {
        const li = records.children[at];
        const { song, artist } = splitTitle(each, t("shelf.untitled"));
        /** @type {HTMLElement} */ (li.querySelector(".title")).textContent = song;
        /** @type {HTMLElement} */ (li.querySelector(".artist")).textContent = artist;
      });
    }
    if (held && !records.contains(document.activeElement)) {
      const card = downloadItems.find((li) => li.dataset.download === held);
      const recordId = mirror.state.library?.downloads.find((each) => each.id === held)?.record_id ?? "";
      (card?.querySelector("button") ?? card ?? again(recordId, -1, ".play"))?.focus({ preventScroll: true });
    }
    drawWarning();
    empty.hidden = mirror.rev < 0 || records.childElementCount > 0 || Boolean(mirror.state.library?.unread.length);
    titleRow.hidden = !empty.hidden;
    for (const li of records.querySelectorAll("li")) {
      li.toggleAttribute("data-on-deck", onDeck(li.dataset.id));
    }
  }

  cancel.addEventListener("click", () => renaming.close());
  orders.addEventListener("click", (event) => {
    const picked = event.target instanceof Element ? event.target.closest("button") : null;
    if (!picked) return;
    order = picked.value;
    sequence.length = 0;
    for (const each of orders.querySelectorAll("button")) each.setAttribute("aria-pressed", String(each === picked));
    draw();
  });
  const place = document.getElementById("shelf-order");
  if (place) {
    new ResizeObserver(([{ contentRect }]) => {
      if (contentRect.height) records.style.setProperty("--head-height", `${contentRect.height}px`);
      else records.style.removeProperty("--head-height");
    }).observe(head);
    const lay = () => (compact.matches ? place : head).moveBefore(orders, null);
    compact.addEventListener("change", lay);
    lay();
  }
  /**
   * A button of the order that loses the focus as its place hides, as the window widens, takes it back once laid out,
   * with its new place kept in view for that frame. A focus that leaves by a click elsewhere, where the place hides only
   * as the focus left, stays where it went. Where the order stays hidden, as it does with the last record gone, the
   * focus goes to the search. As the window loses the focus, the order stays in view until the window has it again, so
   * the browser gives it back to the same button.
   */
  orders.addEventListener("focusout", (event) => {
    const left = event.target;
    if (event.relatedTarget || !(left instanceof HTMLElement)) return;
    orders.toggleAttribute("data-held", true);
    if (!document.hasFocus()) {
      addEventListener("focus", () => orders.removeAttribute("data-held"), { once: true });
      return;
    }
    if (seen(orders)) {
      orders.removeAttribute("data-held");
      return;
    }
    requestAnimationFrame(() => {
      if (document.activeElement === document.body) left.focus();
      orders.removeAttribute("data-held");
      const search = /** @type {HTMLElement | null} */ (document.querySelector("#search .pill"));
      if (document.activeElement === document.body) search?.focus({ preventScroll: true });
    });
  });
  menu.addEventListener("click", () => menu.hidePopover());
  addEventListener("resize", () => menu.hidePopover?.());
  menu.addEventListener("toggle", () => {
    if (!opener) return;
    const open = menu.matches(":popover-open");
    opener.setAttribute("aria-expanded", String(open));
    if (!open) opener = null;
  });
  /**
   * Opens the menu of a record, at the point of a right click or a long press, or under the control that asks for it:
   * its More button, or a control of another piece, such as the ⋯ of a quick sound, that sends ritmelli:record-menu
   * with the id of the record and keeps its click from toggling the menu. The control then targets the menu, so a press
   * on it leaves the menu open, and its next click closes it. The control takes the focus first, for the browser to give
   * it back as the menu closes.
   * @param {string} id
   * @param {{x: number, y: number}} [point]
   * @param {EventTarget | null} [more]
   */
  function showMenu(id, point, more = records.querySelector(`li[data-id="${CSS.escape(id)}"] .more`)) {
    const current = shelf.find((each) => each.id === id);
    if (!current || !(more instanceof HTMLButtonElement)) return;
    if (!point && opener === more && menu.matches(":popover-open")) return menu.hidePopover();
    opener?.setAttribute("aria-expanded", "false");
    menu.hidePopover();
    opener = more;
    menuId = id;
    more.popoverTargetElement = menu;
    toResume.hidden = current.last_position <= RESUME_PAST_SECONDS;
    toQuick.hidden = short(current);
    toYoutube.hidden = !VIDEO_ID.test(current.youtube_id ?? "");
    opened(current, more);
    more.focus({ preventScroll: true });
    openMenu(menu, more, point);
    more.setAttribute("aria-expanded", "true");
  }
  document.addEventListener("ritmelli:record-menu", (event) => {
    if (event instanceof CustomEvent) showMenu(event.detail.id, undefined, event.target);
  });

  const syncDrag = dragToDock(root, records, {
    record: (id) => shelf.find((each) => each.id === id),
    enqueue: (each) => enqueue(each, false),
    t,
  });
  /**
   * A long press on a record, or a right click, opens its menu at the point of the press once let go, so the release
   * lands on no open menu. A finger that moves past HOLD_MOVE_PX opens no menu, even if it comes back. Keep track
   * until release, as the browser can still send a click after either gesture.
   */
  function openMenuOnHold() {
    /** @type {{id: number, recordId: string, x: number, y: number, ready: boolean, moved: boolean, timer: number} | null} */
    let hold = null;
    let touchedAt = 0;
    let suppressClick = false;
    let suppressTimer = 0;

    /** @param {NonNullable<typeof hold>} active */
    function cancelHold(active) {
      clearTimeout(active.timer);
      hold = null;
    }

    function resetClick() {
      suppressClick = false;
      clearTimeout(suppressTimer);
    }

    root.addEventListener("pointerdown", resetClick, true);
    root.addEventListener("click", (event) => {
      if (!suppressClick || event.detail === 0) return;
      resetClick();
      event.preventDefault();
      event.stopImmediatePropagation();
    }, true);

    records.addEventListener("pointerdown", (event) => {
      if (hold || event.pointerType === "mouse" || event.button !== 0 || !event.isPrimary) return;
      const recordId = event.target instanceof Element ? event.target.closest(".play")?.closest("li[data-id]")?.getAttribute("data-id") : null;
      if (!recordId) return;
      const active = { id: event.pointerId, recordId, x: event.clientX, y: event.clientY, ready: false, moved: false, timer: 0 };
      active.timer = setTimeout(() => { active.ready = true; }, HOLD_MS);
      hold = active;
    });

    /** @param {PointerEvent} event */
    function trackHold(event) {
      if (!hold || event.pointerId !== hold.id) return;
      if (!hold.moved && Math.hypot(event.clientX - hold.x, event.clientY - hold.y) > HOLD_MOVE_PX) {
        clearTimeout(hold.timer);
        hold.moved = true;
      }
      return hold;
    }

    addEventListener("pointermove", trackHold);
    addEventListener("pointerup", (event) => {
      const active = trackHold(event);
      if (!active) return;
      const { recordId, ready, moved, x, y } = active;
      cancelHold(active);
      if (!ready && !moved) return;
      touchedAt = Date.now();
      suppressClick = true;
      suppressTimer = setTimeout(() => { suppressClick = false; }, CLICK_GUARD_MS);
      if (!moved) setTimeout(() => showMenu(recordId, { x, y }), 0);
    });

    addEventListener("pointercancel", (event) => {
      if (hold?.id === event.pointerId) cancelHold(hold);
    });

    records.addEventListener("contextmenu", (event) => {
      const recordId = event.target instanceof Element ? event.target.closest(".play")?.closest("li[data-id]")?.getAttribute("data-id") : null;
      if (!recordId) return;
      event.preventDefault();
      if (hold || Date.now() - touchedAt < CONTEXT_GUARD_MS) return;
      const open = () => showMenu(recordId, { x: event.clientX, y: event.clientY });
      if (!event.buttons) return open();
      addEventListener("pointerup", () => setTimeout(open, 0), { once: true });
    });
  }
  openMenuOnHold();
  mirror.subscribe(draw);
  draw();
  return { warning, lines: warningLines, records };
}
