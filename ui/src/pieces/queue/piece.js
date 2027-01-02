import { notice, noticeDone } from "../../notice.js";
import { bolded } from "../bold.js";
import { counted } from "../counted.js";
import { cover } from "../cover.js";
import { icon } from "../icons.js";
import { openModal } from "../overlay.js";
import { toldStart, turnKey } from "../play.js";
import { pressUnderFinger } from "../press.js";
import { refract } from "../refraction.js";
import { paintSave, pressSave, saveButton, saveLook, showsSave, videoOn } from "../save/button.js";
import { seen } from "../seen.js";
import "../sheen.js";
import { switchButton } from "../switch.js";
import { guardTaps } from "../taps.js";
import { tempoOf } from "../tempo.js";
import { splitTitle } from "../title.js";

/** @import { QueueEntry } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const DRAWING_PX = 12;
const EDGE_SPEED = 8;
const DOUBLE_TAP_MS = 500;
const SKELETON = `<div class="scroll"><header><h2></h2><span class="count"></span><label class="autoplay"><span aria-hidden="true"></span></label></header>
<ol><li class="section" role="none"><h3></h3><button type="button" class="shuffle">${icon("shuffle")}</button><button type="button" class="clear"></button></li><li class="section" role="none"><h3></h3></li></ol>
<p class="off"></p><p class="empty"></p><div class="first"><p></p><button type="button">${icon("search")}<span></span></button></div></div>
<dialog class="glass-floating compact" aria-labelledby="queue-clear-asked"><form method="dialog"><p id="queue-clear-asked"></p><button class="glass-key" value="no"></button><button class="glass-key" value="yes"></button></form></dialog>`;
const WORDS = [
  [".clear", "queue.clear"],
  [".off", "queue.similar_off"],
  [".empty", "queue.no_entries"],
  [".first span", "queue.search"],
  [".autoplay span", "queue.autoplay"],
  ["dialog p", "queue.clear_asked"],
  ["[value=no]", "queue.cancel"],
  ["[value=yes]", "queue.clear"],
];

/** @param {number} seconds */
function clock(seconds) {
  const whole = Math.max(0, Math.floor(seconds));
  const two = (/** @type {number} */ part) => String(part).padStart(2, "0");
  const [hours, minutes, rest] = [Math.floor(whole / 3600), Math.floor((whole % 3600) / 60), whole % 60];
  return hours ? `${hours}:${two(minutes)}:${two(rest)}` : `${minutes}:${two(rest)}`;
}

/**
 * @param {string} className
 * @param {string} label
 * @param {string} drawing
 */
function button(className, label, drawing) {
  const made = Object.assign(document.createElement("button"), { type: "button", className, innerHTML: drawing });
  made.setAttribute("aria-label", label);
  return made;
}

/**
 * @param {string} className
 * @param {string} text
 */
function line(className, text) {
  return Object.assign(document.createElement("span"), { className, textContent: text });
}

/**
 * The row of an entry. Save holds its looks one over the other, for the sheet of the save button to show the one of its
 * look: the bookmark with its short name under it, as Remove has, also for a download to try again; the ring of the
 * download; the check of a video on the shelf with Saved under it, which takes no press, as a record leaves the shelf
 * from its menu, and whose label says it is on the shelf, in place of the label of the save key that removes it.
 * Remove holds the trash can of the desk and the × of the phone, for the sheet of the queue to show the one of the
 * pointer. SYNC ready shows while a beat transition is armed on the entry. In Up next, a similar entry says that it is
 * one, as the title over it does not.
 * @param {QueueEntry} entry
 * @param {boolean} upNext
 * @param {Tools["t"]} t
 */
function row(entry, upNext, t) {
  const { title } = entry;
  const { song, artist } = splitTitle(entry);
  const li = Object.assign(document.createElement("li"), { className: upNext ? "up-next sheen" : "sheen" });
  li.dataset.qid = entry.qid;
  const length = entry.duration !== null && clock(entry.duration);
  const about = line("about", "");
  const ready = line("sync", t("queue.sync_ready"));
  ready.insertAdjacentHTML("afterbegin", icon("sync-ready"));
  const save = saveButton("", title);
  const get = `<span class="get">${icon("bookmark")}${line("name", t("queue.save_short")).outerHTML}</span>`;
  const ring = '<span class="gauge"><span class="ring" aria-hidden="true"></span></span>';
  const kept = `<span class="kept">${icon("check")}${line("name", t("queue.saved")).outerHTML}</span>`;
  const looks = `${get}${ring}${kept}`;
  const play = button("play", t("queue.play", { title }), "");
  const remove = button("remove", t("queue.remove", { title }), icon("trash") + icon("x"));
  remove.append(line("name", t("queue.remove_short")));
  play.append(cover(entry, true), line("title", song), about);
  li.append(play, ready, save, remove, button("handle", t("queue.move", { title }), icon("grip")));
  /** @param {Pick<Tools["mirror"], "state" | "caps">} mirror */
  const paint = ({ state, caps }) => {
    const video = videoOn(state, entry.ref, entry.video);
    save.dataset.video = video;
    const { look, percent } = saveLook(state, video);
    showsSave(state, entry.video ?? "", false);
    save.hidden = !showsSave(state, video, entry.similar) || !caps.includes("save");
    if (!save.hidden) paintSave(save, state, look === "saved" ? () => t("queue.saved_label", { title }) : t, looks);
    save.ariaDisabled = look === "saved" ? "true" : null;
    const { qid, coming } = state.transition ?? {};
    ready.hidden = qid !== entry.qid || !coming?.beat;
    const bpm = tempoOf(entry);
    const usual = [upNext && entry.similar && t("queue.similar"), artist, bpm && t("queue.bpm", { bpm: Math.round(bpm) }), length];
    const text = look === "downloading" ? t("queue.downloading", { percent })
      : look === "retry" ? t("queue.not_downloaded") : usual.filter(Boolean).join(" · ");
    if (about.textContent !== text) about.textContent = text;
  };
  return { li, paint };
}

/**
 * Whether a click on `target` plays the entry of its row: anywhere in the row but on its other buttons.
 * @param {EventTarget | null} target
 */
export function playsRow(target) {
  const at = target instanceof Element ? target : null;
  const pressed = at?.closest("button");
  return Boolean(at?.closest("li[data-qid]")) && (!pressed || pressed.classList.contains("play"));
}

/**
 * The box that scrolls an element: the element itself, or the nearest one around it that does.
 * @param {HTMLElement} each
 * @returns {HTMLElement}
 */
function scrollBox(each) {
  const around = each.parentElement;
  return !around || /auto|scroll/.test(getComputedStyle(each).overflowY) ? each : scrollBox(around);
}

/** @param {Element} each */
function middle(each) {
  const { top, height } = each.getBoundingClientRect();
  return top + height / 2;
}

/**
 * The queue in the order it plays, in two parts: Up next, each entry through the last one a person chose, a similar
 * entry among them too, and then the similar entries after it, under the title of the track they are similar to. A
 * click on a row plays it, outside its other buttons. The second click of a double click plays nothing: the first one
 * may have put another row under the pointer. A move and a drag count the place of an entry in the whole queue,
 * across the two parts. A dragged row passes a title only together with the entry beyond it, and the title of the
 * similar entries moves to stay after the last entry a person chose, named for the entry under it and hidden with none,
 * so the row shows where it will play. The title of Up next holds Shuffle, with two entries a person chose or more, or
 * one while it is on, and Clear, which asks in a dialog of glass and takes out the entries a person chose, keeping the
 * similar ones. On the desk, with the queue and the shelf empty, as on the first open, the queue says how to choose what
 * plays next, with a key that opens the search.
 * The list is not drawn again while a row is dragged, so a dropped row goes right after the nearest row above it whose
 * entry is still in the queue.
 * Shuffle, Clear and Save show only to a role that may send them. When the last entry leaves with the focus in it, the
 * focus goes to the switch of the similar tracks, or to the name of the queue for a role that does not see the switch.
 * On the phone the queue is named Up next, with no count, as the approved prototype of the phone names it; Shuffle sits
 * beside that name with Repeat, lit while repeat is on, and the title of the entries through the last one a person
 * chose says that a person chose them, with Clear. A press of Shuffle can hide it, and Repeat moves into its place, where
 * the second tap of a double tap would turn it on. So with Shuffle hidden, Repeat drops a tap that comes within
 * DOUBLE_TAP_MS of one on Shuffle, with none between them but those it dropped. An iPhone counts each tap as a single
 * one, so the time from one to the other tells, and not the click count.
 * A touch removes only on the drawing of Remove, and on the phone Remove goes down only where its click removes, so it
 * shows no press that the click then refuses.
 * However the box around the list scrolls, a dragged row stays under the pointer. Held past an edge of that box, it
 * scrolls the box EDGE_SPEED px a second for each px past it; a row that was past the edge when it was pressed counts
 * from there, so a press with no move scrolls nothing. A queue that hides during a drag keeps the row at its place, and
 * one row at a time is dragged.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
  sheet.href = new URL("piece.css", import.meta.url).href;
  document.head.append(sheet);
  root.innerHTML = SKELETON;
  root.setAttribute("data-takes-records", "");
  const found = (/** @type {string} */ selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  for (const [selector, key] of WORDS) found(selector).textContent = t(key);
  const [list, clear, off, empty, autoplayLabel] = [found("ol"), found(".clear"), found(".off"), found(".empty"), found(".autoplay")];
  const [upHead, upTitle, similarHead, similarTitle] = [found(".section"), found("h3"), found(".section + .section"), found(".section + .section h3")];
  const [shuffle, first, search] = [found(".shuffle"), found(".first"), found(".first button")];
  const desk = Boolean(root.closest(".desk"));
  const phone = mirror.role === "phone";
  const heading = found("h2");
  heading.textContent = t(phone ? "queue.title" : "queue.heading");
  const repeat = phone ? Object.assign(document.createElement("button"), {
    type: "button", className: "repeat", title: t("queue.repeat"), innerHTML: icon("repeat"),
  }) : null;
  const autoplay = switchButton(t("queue.autoplay"));
  autoplayLabel.append(autoplay);
  shuffle.title = t("queue.shuffle");
  found(".first p").append(...bolded(t("queue.first", { add: t("search.result.add") })));
  const count = found(".count");
  if (repeat) count.replaceWith(shuffle, repeat);
  const asked = /** @type {HTMLDialogElement} */ (found("dialog"));
  refract(asked, "floating");
  const entries = () => [...list.querySelectorAll("li[data-qid]")];
  let last = "";
  let dragging = false;
  /**
   * The entry that the person moved, which the next draw follows to its place. Any draw follows the row with the focus
   * while the person is on the keyboard and the row is in view, so that the next key acts on a row that shows. No other
   * draw scrolls the list.
   */
  let carried = "";
  /**
   * Whether the person is on the keyboard: from a Tab, an arrow on a handle, or Enter or Space on a button, until a
   * click or a tap. `:focus-visible` cannot tell, since any key turns it on for a button that a click left with the
   * focus.
   */
  let onKeys = false;
  let rows = /** @type {ReturnType<typeof row>[]} */ ([]);
  let press = new PointerEvent("pointerdown");
  let before = press;
  window.addEventListener("pointerdown", (event) => {
    [before, press] = [press, event];
  }, true);
  window.addEventListener("keydown", ({ key }) => {
    onKeys ||= key === "Tab";
  }, true);
  // The click of a key has a count of 0.
  window.addEventListener("click", ({ detail }) => {
    onKeys = !detail;
  }, true);

  const showSimilarHead = () => {
    const under = similarHead.nextElementSibling?.getAttribute("data-qid");
    const entry = (mirror.state.queue?.items ?? []).find((each) => each.qid === under);
    similarHead.hidden = !entry;
    const seed = entry?.seed_title;
    const titled = seed && splitTitle({ title: seed, channel: null, album_title: null, album_artist: null }).song;
    const similar = titled ? t("queue.similar_to", { title: titled }) : t("queue.similar_heading");
    if (similarTitle.textContent !== similar) similarTitle.textContent = similar;
  };
  const draw = () => {
    const items = mirror.state.queue?.items ?? [];
    const on = mirror.state.autoplay?.on;
    autoplayLabel.hidden = on === undefined;
    autoplay.setAttribute("aria-checked", String(Boolean(on)));
    const chosen = items.reduce((upTo, entry, at) => (entry.similar ? upTo : at + 1), 0);
    const fresh = desk && !items.length && mirror.rev >= 0 && !mirror.state.library?.shelf.length;
    const lost = /** @type {HTMLElement} */ (document.activeElement);
    upHead.hidden = !chosen;
    const upNamed = phone ? counted(t, chosen, "queue.chosen_one", "queue.chosen_other") : t("queue.title");
    if (upTitle.textContent !== upNamed) upTitle.textContent = upNamed;
    clear.hidden = !mirror.caps.includes("clear");
    shuffle.hidden = !mirror.caps.includes("shuffle") || items.filter((entry) => !entry.similar).length < (mirror.state.queue?.shuffle ? 1 : 2);
    drawShuffle();
    drawRepeat?.();
    off.hidden = on !== false || fresh;
    first.hidden = !fresh;
    if ([clear, shuffle, search].includes(lost) && lost.closest("[hidden]")) (upHead.hidden ? autoplay : clear).focus();
    const written = items.length ? counted(t, items.length, "queue.count_one", "queue.count_other") : "";
    if (count.textContent !== written) count.textContent = written;
    empty.hidden = items.length > 0 || mirror.rev < 0 || fresh;
    const shown = JSON.stringify(items);
    const built = shown !== last && !dragging;
    if (built) rows = items.map((entry, at) => row(entry, at < chosen, t));
    for (const { paint } of rows) paint(mirror);
    if (!built) return;
    last = shown;
    const focused = document.activeElement;
    const held = focused && list.contains(focused) && focused.closest("li[data-qid]");
    const control = held ? `.${focused.classList[0]}:not([hidden])` : "";
    const at = held ? entries().indexOf(held) : -1;
    const box = scrollBox(list);
    const { scrollTop } = box;
    const { top, bottom } = box.getBoundingClientRect();
    const reached = held && onKeys ? focused.getBoundingClientRect() : null;
    const follows = reached !== null && reached.bottom > top && reached.top < bottom;
    for (const each of entries()) each.remove();
    upHead.after(...rows.slice(0, chosen).map(({ li }) => li));
    similarHead.after(...rows.slice(chosen).map(({ li }) => li));
    showSimilarHead();
    // With the focus in the list, the browser scrolls it as its rows leave.
    box.scrollTop = scrollTop;
    const followed = carried;
    carried = "";
    if (!held) return;
    const now = entries();
    const back = list.querySelector(`[data-qid="${held.getAttribute("data-qid")}"]`) ?? now[Math.min(at, now.length - 1)];
    const how = { preventScroll: !follows && back?.getAttribute("data-qid") !== followed };
    back?.querySelector("button")?.focus(how);
    const again = back?.querySelector(control) ?? back?.querySelector("button")
      ?? (autoplayLabel.hidden ? Object.assign(heading, { tabIndex: -1 }) : autoplay);
    if (again instanceof HTMLElement) again.focus(how);
  };
  const redraw = () => {
    last = "";
    draw();
  };
  const told = async (/** @type {Promise<Reply>} */ sent, done = "") => {
    const reply = await sent;
    if (!reply.ok) notice(reply.error);
    else if (done) noticeDone(done);
    return reply.ok;
  };
  const onDrawing = (/** @type {Element} */ pressed, /** @type {PointerEvent} */ at) => {
    const drawn = [...pressed.querySelectorAll("svg")].find((each) => seen(each)) ?? pressed;
    const { left, top, width, height } = drawn.getBoundingClientRect();
    const near = (/** @type {number} */ distance) => Math.abs(distance) <= DRAWING_PX / 2;
    return at.pointerType !== "touch" || (near(at.clientX - left - width / 2) && near(at.clientY - top - height / 2));
  };
  const move = async (/** @type {HTMLElement} */ li, /** @type {number} */ to) => {
    carried = String(li.dataset.qid);
    if (!(await told(send("move", { qid: carried, to })))) redraw();
  };

  guardTaps(root, "data-qid");
  list.addEventListener("click", (event) => {
    const at = event.target instanceof Element ? event.target : null;
    const pressed = at?.closest("button");
    const qid = at?.closest("li")?.dataset.qid;
    if (!qid) return;
    if (event.detail < 2 && playsRow(at)) toldStart(send("play_queued", { qid }), mirror);
    if (pressed?.classList.contains("remove") && (!event.detail || onDrawing(pressed, press))) told(send("remove", { qid }));
    if (pressed?.classList.contains("save") && pressed.ariaDisabled !== "true") pressSave(pressed, { send, mirror, t });
  });
  if (phone) pressUnderFinger(list, ".remove", true, onDrawing);
  list.addEventListener("keydown", (event) => {
    const step = event.key === "ArrowUp" ? -1 : event.key === "ArrowDown" ? 1 : 0;
    const li = event.target instanceof Element && event.target.matches(".handle") ? event.target.closest("li") : null;
    if (!step || !li) return;
    event.preventDefault();
    onKeys = true;
    const to = entries().indexOf(li) + step;
    if (to >= 0 && to < entries().length) move(li, to);
  });
  list.addEventListener("pointerdown", (event) => {
    const handle = event.target instanceof Element ? event.target.closest(".handle") : null;
    const li = handle?.closest("li");
    if (!(handle instanceof HTMLElement) || !li || dragging || event.button > 0) return;
    const from = entries().indexOf(li);
    const picked = new Set((mirror.state.queue?.items ?? []).filter((entry) => !entry.similar).map((entry) => entry.qid));
    const done = new AbortController();
    const [box, pressed] = [scrollBox(list), li.getBoundingClientRect()];
    let [moved, owed, scrolling] = [0, 0, false];
    const past = () => {
      const { top, bottom } = box.getBoundingClientRect();
      const up = Math.max(pressed.top + moved - top, moved);
      const down = Math.min(pressed.bottom + moved - bottom, moved);
      return Math.min(0, up) + Math.max(0, down);
    };
    const beside = (/** @type {number} */ step) => entries()[entries().indexOf(li) + step];
    const follow = () => {
      if (!box.clientHeight) return;
      li.style.transform = "";
      for (let each = beside(-1); each && pressed.top + moved < middle(each); each = beside(-1)) li.after(each);
      for (let each = beside(1); each && pressed.bottom + moved > middle(each); each = beside(1)) li.before(each);
      const lastChosen = entries().filter((each) => picked.has(each.getAttribute("data-qid") ?? "")).at(-1) ?? upHead;
      lastChosen.after(similarHead);
      showSimilarHead();
      li.style.transform = `translateY(${pressed.top + moved - li.getBoundingClientRect().top}px)`;
    };
    const scrollOn = (/** @type {number} */ now, previous = now) => {
      if (done.signal.aborted) return;
      const [by, start] = [past(), box.scrollTop];
      owed += by * EDGE_SPEED * (now - previous) / 1000;
      const step = Math.trunc(owed);
      owed -= step;
      li.style.transform = "";
      box.scrollTop += step;
      follow();
      scrolling = by !== 0 && (!step || box.scrollTop !== start);
      if (scrolling) requestAnimationFrame((next) => scrollOn(next, now));
    };
    const held = () => {
      follow();
      if (scrolling || !past()) return;
      scrolling = true;
      requestAnimationFrame((now) => scrollOn(now));
    };
    handle.setPointerCapture(event.pointerId);
    dragging = true;
    li.classList.add("dragged");
    const another = (/** @type {PointerEvent} */ { pointerId }) => pointerId !== event.pointerId;
    handle.addEventListener("pointermove", (moving) => {
      if (another(moving)) return;
      moved = moving.clientY - event.clientY;
      held();
    }, { signal: done.signal });
    box.addEventListener("scroll", held, { signal: done.signal });
    const dropped = (/** @type {PointerEvent} */ ended) => {
      if (another(ended)) return;
      done.abort();
      dragging = false;
      li.style.transform = "";
      li.classList.remove("dragged");
      const shown = entries().map((each) => each.getAttribute("data-qid") ?? "");
      const qid = String(li.dataset.qid);
      const at = shown.indexOf(qid);
      const queued = (mirror.state.queue?.items ?? []).map((entry) => entry.qid);
      const others = queued.filter((each) => each !== qid);
      const above = shown.slice(0, at).filter((each) => others.includes(each)).at(-1);
      const to = others.indexOf(above ?? "") + 1;
      if (at !== from) move(li, to);
      if (at === from || to === queued.indexOf(qid)) redraw();
    };
    handle.addEventListener("pointerup", dropped, { signal: done.signal });
    handle.addEventListener("pointercancel", dropped, { signal: done.signal });
  });
  clear.addEventListener("click", () => {
    asked.returnValue = "";
    openModal(asked, () => (upHead.hidden ? autoplay : clear));
  });
  asked.addEventListener("close", () => {
    if (asked.returnValue === "yes") told(send("clear", { keep_similar: true }), t("queue.cleared"));
  });
  repeat?.addEventListener("click", (event) => {
    const again = shuffle.contains(/** @type {Node | null} */ (before.target)) && press.timeStamp - before.timeStamp < DOUBLE_TAP_MS;
    if (!event.detail || !shuffle.hidden || !again) return;
    press = before;
    event.stopImmediatePropagation();
  });
  const drawShuffle = turnKey(shuffle, "shuffle", { send, mirror }, told);
  const drawRepeat = repeat && turnKey(repeat, "repeat", { send, mirror }, told);
  search.addEventListener("click", () => document.dispatchEvent(new Event("ritmelli:open-search")));
  autoplay.addEventListener("click", () => {
    told(send("autoplay", { on: !mirror.state.autoplay?.on }));
  });
  mirror.subscribe(draw);
  draw();
}
