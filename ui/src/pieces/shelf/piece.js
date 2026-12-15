import { notice, noticeDone } from "../../notice.js";
import { paint } from "../../pixel/engine.js";
import { woodenBox } from "../../pixel/sheets/quick.js";
import { said } from "../../texts.js";
import { counted } from "../counted.js";
import { cover } from "../cover.js";
import { icon } from "../icons.js";
import { covered, openMenu, openModal } from "../overlay.js";
import { noticeQueued } from "../queue/queued.js";
import { quick, short, timeOf, tip } from "../quick/piece.js";
import { refract } from "../refraction.js";
import { splitTitle } from "../title.js";
import { dragToDock } from "./drag.js";

/** @import { Commands, LibraryDownload, LibraryRecord } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const RESUME_PAST_SECONDS = 5;
const KEYS = 9;
const HOP_PX = 6;
const HOP_MS = 300;
const HOLD_MS = 450;
const HOLD_MOVE_PX = 8;
const CONTEXT_GUARD_MS = 800;
const CLICK_GUARD_MS = 400;
const SHELF_FILE = "library/shelf.json";
const SOUND_ICONS = ["", "trumpet", "clap", "smile", "drum", "bell", "trophy", "cricket", "trombone"];
const ORDERS = ["all", "most_played", "recent"];

const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
const twoDeck = matchMedia("(min-width: 1400px) and (min-aspect-ratio: 20/19)");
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
 * @param {string} drawing
 * @param {string} [text]
 */
function item(name, drawing, text = "") {
  return `<button class="${name}" type="button">${icon(drawing)}<span>${text}</span></button>`;
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const choices = SOUND_ICONS.map((name) => {
    const named = t(`shelf.icon_${name || "default"}`);
    return `<label><input class="sr" type="radio" name="icon" value="${name}" aria-label="${named}">${icon(name)}</label>`;
  });
  root.innerHTML = `<div id="shelf-unread" class="glass-floating" role="status">${icon("warning")}<div class="files"></div></div>
<section class="quick"><h2>${t("shelf.quick")}</h2><p class="count"></p><div class="sounds"></div></section>
<div class="head"><h2>${t("shelf.title")} <span class="count"></span></h2>
<div class="order" role="group" aria-label="${t("shelf.order")}">${ORDERS.map((name) =>
  `<button type="button" value="${name}" aria-pressed="${name === "all"}">${t(`shelf.order_${name}`)}</button>`).join("")}</div></div>
<ul class="records"></ul>
<div class="empty"><span class="first-record" aria-hidden="true"><span>${icon("waveform")}</span></span>
<h2>${t("shelf.empty")}</h2><p>${t("shelf.empty_hint")}</p></div>
<div class="menu glass-floating" popover><div class="heading"></div><hr>${item("resume", "play")}
${item("now", "play", t("shelf.play_now"))}${item("next", "plus", t("shelf.play_next"))}
${item("enqueue", "queue", t("shelf.add_to_queue"))}<hr>${item("quick-sounds", "bolt")}${item("rename", "edit", t("shelf.rename"))}
${item("youtube", "external", t("shelf.open_youtube"))}<hr>${item("delete", "trash", t("shelf.delete"))}</div>
<dialog class="glass-floating compact" aria-labelledby="shelf-rename-title"><form method="dialog">
<h2 id="shelf-rename-title">${t("shelf.rename_title")}</h2><label>${t("shelf.rename_label")} <input></label>
<label>${t("shelf.short_title_label")} <input></label><fieldset><legend>${t("shelf.icon")}</legend>
${choices.join("")}</fieldset><p><button class="glass-key" type="button">${t("shelf.cancel")}</button> <button class="glass-key" value="save">${t("shelf.save_name")}</button></p>
</form></dialog>
<dialog class="glass-floating compact" aria-labelledby="shelf-delete-title"><form method="dialog"><h2 id="shelf-delete-title"></h2><p>${t("shelf.delete_text")}</p>
<p><button class="glass-key">${t("shelf.cancel")}</button> <button class="glass-key delete" value="delete">${t("shelf.delete")}</button></p>
</form></dialog>`;
  /** @param {string} name */
  const part = (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`));
  const [unreadFiles, quickSounds, sounds, records, empty, menu, heading, head, orders] =
    ["files", "quick", "sounds", "records", "empty", "menu", "heading", "head", "order"].map(part);
  const unread = /** @type {HTMLElement} */ (unreadFiles.parentElement);
  refract(unread, "floating");
  const [soundCount, recordCount] = root.querySelectorAll(".count");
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
  let order = "all";
  /** @type {string[]} */
  const sequence = [];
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
   * sound its short title for the phone, which an empty field clears, and its icon.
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
    toResume.hidden = each.last_position <= RESUME_PAST_SECONDS;
    resumeText.textContent = t("shelf.resume_from", { time: clock(each.last_position) });
    toResume.onclick = () => ask("play", { id: each.id, resume: true });
    toPlayNow.onclick = () => ask("play", { id: each.id });
    toPlayNext.onclick = () => enqueue(each, true);
    toQueue.onclick = () => enqueue(each, false);
    toQuick.hidden = short(each);
    quickText.textContent = t(each.quick ? "shelf.remove_quick" : "shelf.add_quick");
    toQuick.onclick = () => {
      ask("edit", { id: each.id, quick: !each.quick }, t(each.quick ? "shelf.quick_removed" : "shelf.quick_added"));
    };
    toYoutube.hidden = !each.youtube_id;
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

  /**
   * @param {LibraryRecord} each
   * @param {number} index
   */
  function record(each, index) {
    const li = made("li", "record");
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
    const dot = made("span", "dot");
    dot.innerHTML = icon("play");
    play.append(shelfCover(each), dot);
    const tag = made("span", "tag");
    if (index < KEYS) {
      const key = made("kbd", "key", String(index + 1));
      key.title = t("shelf.key_hint", { n: index + 1 });
      tag.append(key);
    }
    const { song, artist } = splitTitle(each, t("shelf.untitled"));
    tag.append(made("span", "title", song), made("span", "artist", artist));
    play.append(tag);
    const more = made("button", "more");
    more.innerHTML = icon("more");
    more.setAttribute("aria-label", t("shelf.more", { title: each.title }));
    more.setAttribute("aria-expanded", "false");
    more.popoverTargetElement = menu;
    more.addEventListener("click", (event) => {
      event.preventDefault();
      showMenu(each.id);
    });
    li.append(play, more);
    return li;
  }

  /** @param {LibraryRecord} each */
  function sound(each) {
    const button = Object.assign(made("button", "sound"), { value: each.id });
    button.setAttribute("aria-label", t("shelf.play_over", { title: each.title }));
    button.addEventListener("click", () => ask("play", { id: each.id, on_top: true }));
    const time = timeOf(each);
    if (root.closest(".desk")) button.title = tip(each);
    button.append(made("span", "lamp"), made("span", "title", each.title), made("span", "time", time));
    return button;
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

  /** @param {string} file */
  function warning(file) {
    return made("p", "", t(file === SHELF_FILE ? "shelf.read_only" : "shelf.unread", { file }));
  }

  /** @param {string | undefined} id */
  const onDeck = (id) => mirror.state.playback?.track?.ref === `shelf:${id}`;

  /**
   * The records in the shelf order picked. All is the order of the shelf with the record on the deck last, so the hero
   * over the shelf does not show its cover again right above it: it changes when a record comes in or leaves or another
   * track takes the deck, as in the approved prototype of the glass desk. Most played and Recent are made at the first
   * draw that has records after a button of the order is pressed; a record that comes in later goes to the end, or back
   * to its place when it left since that press, and a listen counted moves no record until the next press.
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
    const files = mirror.state.library?.unread ?? [];
    const fields = shelf.map((each) => [each.id, each.title, each.duration, each.quick, each.last_position, each.thumb]);
    const shown = JSON.stringify([fields, files]);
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
      menu.hidePopover();
      const kept = records.contains(document.activeElement) ? document.activeElement?.closest("li[data-id]") : null;
      const part = document.activeElement?.matches(".more") ? ".more" : ".play";
      const at = kept ? [...records.children].indexOf(kept) : -1;
      const id = kept?.getAttribute("data-id") ?? "";
      const moved = order === "all" && kept?.hasAttribute("data-on-deck") !== onDeck(id);
      records.replaceChildren(...shelf.map(record), ...downloadItems);
      if (kept) again(moved ? "" : id, at, part)?.focus({ preventScroll: true });
      syncDrag();
      sounds.replaceChildren(...shelf.filter(quick).map(sound));
      soundCount.textContent = counted(t, sounds.childElementCount, "shelf.sound_count_one", "shelf.sound_count");
      recordCount.textContent = counted(t, shelf.length, "shelf.record_count_one", "shelf.record_count");
      unreadFiles.replaceChildren(...files.map(warning));
      unread.hidden = !files.length;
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
      const record = mirror.state.library?.downloads.find((each) => each.id === held)?.record_id ?? "";
      (card?.querySelector("button") ?? card ?? again(record, -1, ".play"))?.focus({ preventScroll: true });
    }
    quickSounds.hidden = !sounds.childElementCount;
    empty.hidden = mirror.rev < 0 || records.childElementCount > 0 || !unread.hidden;
    titleRow.hidden = !empty.hidden;
    const deck = mirror.state.playback;
    for (const li of records.querySelectorAll("li")) {
      li.toggleAttribute("data-on-deck", onDeck(li.dataset.id));
    }
    const onTop = new Set(deck?.on_top.map((each) => each.ref));
    for (const button of sounds.querySelectorAll("button")) {
      button.toggleAttribute("data-playing", onTop.has(`shelf:${button.value}`));
    }
    if (root.closest(".desk")) paint(quickSounds, woodenBox(quickSounds));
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
    if (orders.checkVisibility()) {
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
  addEventListener("resize", () => menu.hidePopover());
  menu.addEventListener("toggle", () => {
    if (!opener) return;
    const open = menu.matches(":popover-open");
    opener.setAttribute("aria-expanded", String(open));
    if (!open) opener = null;
  });
  sounds.addEventListener("scroll", () => {
    if (quickSounds.querySelector(":scope > canvas")) paint(quickSounds, woodenBox(quickSounds));
  });
  document.addEventListener("keydown", (event) => {
    const each = /^[1-9]$/.test(event.key) ? shelf[Number(event.key) - 1] : undefined;
    const held = event.ctrlKey || event.altKey || event.metaKey;
    if (!each || held || covered(event.target)) return;
    event.preventDefault();
    ask("play", { id: each.id });
  });
  /**
   * Opens the menu of a record, at the point of a right click or a long press, or under the control that asks for it:
   * its More button, or a control of another piece, such as the ⋯ of a quick sound, that sends ritmelli:record-menu
   * with the id of the record and keeps its click from toggling the menu. The control then targets the menu, so a press
   * on it leaves the menu open, and its next click closes it.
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
    more.popoverTargetElement = menu;
    opened(current, more);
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
   * lands on no open menu. The click a long press can still send after the release does nothing, on the record or on
   * the menu that now lies under the finger.
   */
  function openMenuOnHold() {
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

    root.addEventListener("click", (event) => {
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
      const { recordId, ready, x, y } = hold;
      cancelHold(hold);
      if (!ready) return;
      touchedAt = Date.now();
      suppressClick = true;
      suppressTimer = setTimeout(() => { suppressClick = false; }, CLICK_GUARD_MS);
      setTimeout(() => showMenu(recordId, { x, y }), 0);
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
}
