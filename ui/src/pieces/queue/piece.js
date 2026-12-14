import { notice, noticeDone } from "../../notice.js";
import { scale } from "../../pixel/engine.js";
import { cover } from "../cover.js";
import { openModal } from "../overlay.js";
import { paintSave, pressSave, saveButton, saveLook, showsSave, videoOn } from "../save/button.js";
import { switchButton } from "../switch.js";
import { tempoOf } from "../tempo.js";
import { splitTitle } from "../title.js";

/** @import { QueueEntry, State } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const DRAWN_CROSS_PX = 10;
const CROSS = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 7l10 10M17 7L7 17"/></svg>';
const GRIP = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 9h14M5 15h14"/></svg>';
const SKELETON = `<header><h2></h2><span class="count"></span><button type="button" class="clear"></button></header><ol></ol>
<p class="empty"></p><label class="autoplay"><span aria-hidden="true"></span></label>
<dialog aria-labelledby="queue-clear-asked"><form method="dialog"><p id="queue-clear-asked"></p><button value="no"></button><button value="yes"></button></form></dialog>`;
const WORDS = [
  ["h2", "queue.title"],
  [".clear", "queue.clear"],
  [".empty", "queue.no_entries"],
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
 * @param {string} icon
 */
function button(className, label, icon) {
  const made = Object.assign(document.createElement("button"), { type: "button", className, innerHTML: icon });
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
 * @param {QueueEntry} entry
 * @param {Tools["t"]} t
 */
function row(entry, t) {
  const { title } = entry;
  const { song, artist } = splitTitle(entry);
  const li = Object.assign(document.createElement("li"), { className: entry.similar ? "similar" : "" });
  li.dataset.qid = entry.qid;
  const length = entry.duration !== null && clock(entry.duration);
  const about = line("about", "");
  const save = saveButton("", title);
  const play = button("play", t("queue.play", { title }), "");
  play.append(cover(entry, true), line("title", song), about);
  li.append(play, save, button("remove", t("queue.remove", { title }), CROSS), button("handle", t("queue.move", { title }), GRIP));
  /** @param {State} state */
  const paint = (state) => {
    const video = videoOn(state, entry.ref, entry.video);
    save.dataset.video = video;
    const { look, percent } = saveLook(state, video);
    showsSave(state, entry.video ?? "", false);
    save.hidden = !showsSave(state, video, entry.similar);
    if (!save.hidden) paintSave(save, state, t);
    const bpm = tempoOf(entry);
    const usual = [entry.similar && t("queue.similar"), artist, bpm && t("queue.bpm", { bpm: Math.round(bpm) }), length];
    const text = look === "downloading" ? t("queue.downloading", { percent })
      : look === "retry" ? t("queue.not_downloaded") : usual.filter(Boolean).join(" · ");
    if (about.textContent !== text) about.textContent = text;
  };
  return { li, paint };
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
  sheet.href = new URL("piece.css", import.meta.url).href;
  document.head.append(sheet);
  root.innerHTML = SKELETON;
  const found = (/** @type {string} */ selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  for (const [selector, key] of WORDS) found(selector).textContent = t(key);
  const [list, clear, empty, autoplayLabel] = [found("ol"), found(".clear"), found(".empty"), found(".autoplay")];
  const autoplay = switchButton(t("queue.autoplay"));
  autoplayLabel.append(autoplay);
  const count = found(".count");
  const asked = /** @type {HTMLDialogElement} */ (found("dialog"));
  let last = "";
  let dragging = false;
  let rows = /** @type {ReturnType<typeof row>[]} */ ([]);
  let touched = /** @type {PointerEvent | null} */ (null);
  window.addEventListener("pointerdown", (event) => {
    touched = event.pointerType === "touch" ? event : null;
  }, true);

  const draw = () => {
    const items = mirror.state.queue?.items ?? [];
    const on = mirror.state.autoplay?.on;
    autoplayLabel.hidden = on === undefined;
    autoplay.setAttribute("aria-checked", String(Boolean(on)));
    const hiddenWithFocus = !items.length && document.activeElement === clear;
    clear.hidden = !items.length;
    if (hiddenWithFocus) autoplay.focus();
    const n = items.length.toLocaleString(document.documentElement.lang);
    const counted = items.length ? t(items.length === 1 ? "queue.count_one" : "queue.count_other", { n }) : "";
    if (count.textContent !== counted) count.textContent = counted;
    empty.hidden = items.length > 0 || mirror.rev < 0;
    const seen = JSON.stringify(items);
    const built = seen !== last && !dragging;
    if (built) rows = items.map((entry) => row(entry, t));
    for (const { paint } of rows) paint(mirror.state);
    if (!built) return;
    last = seen;
    const focused = document.activeElement;
    const held = focused && list.contains(focused) && focused.closest("li");
    const control = held ? `.${focused.classList[0]}` : "";
    const at = held ? [...list.children].indexOf(held) : -1;
    list.replaceChildren(...rows.map(({ li }) => li));
    const near = list.children[Math.min(at, list.children.length - 1)];
    const again = held && (list.querySelector(`[data-qid="${held.dataset.qid}"] ${control}`)
      ?? near?.querySelector(`${control}:not([hidden])`) ?? near?.querySelector(".play") ?? autoplay);
    if (again instanceof HTMLElement) again.focus();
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
  const onCross = (/** @type {Element} */ pressed) => {
    const { left, top, width, height } = pressed.getBoundingClientRect();
    const near = (/** @type {number} */ off) => Math.abs(off) <= (DRAWN_CROSS_PX * scale.factor) / 2;
    return !touched || (near(touched.clientX - left - width / 2) && near(touched.clientY - top - height / 2));
  };
  const move = async (/** @type {HTMLElement} */ li, /** @type {number} */ to) => {
    if (!(await told(send("move", { qid: String(li.dataset.qid), to })))) redraw();
  };

  list.addEventListener("click", (event) => {
    const pressed = event.target instanceof Element ? event.target.closest("button") : null;
    const qid = pressed?.closest("li")?.dataset.qid;
    if (!pressed || !qid) return;
    if (pressed.classList.contains("play")) told(send("play_queued", { qid }));
    if (pressed.classList.contains("remove") && (!event.detail || onCross(pressed))) told(send("remove", { qid }));
    if (pressed.classList.contains("save")) pressSave(pressed, { send, mirror, t });
  });
  const sideways = () => getComputedStyle(list).display === "flex";
  list.addEventListener("keydown", (event) => {
    const side = sideways();
    const step = event.key === "ArrowUp" || (side && event.key === "ArrowLeft") ? -1
      : event.key === "ArrowDown" || (side && event.key === "ArrowRight") ? 1 : 0;
    const li = event.target instanceof Element && event.target.matches(".handle") ? event.target.closest("li") : null;
    if (!step || !li) return;
    event.preventDefault();
    const to = [...list.children].indexOf(li) + step;
    if (to >= 0 && to < list.children.length) move(li, to);
  });
  list.addEventListener("pointerdown", (event) => {
    const handle = event.target instanceof Element ? event.target.closest(".handle") : null;
    const li = handle?.closest("li");
    if (!(handle instanceof HTMLElement) || !li || event.button > 0) return;
    const side = sideways();
    const axis = (/** @type {PointerEvent} */ each) => (side ? each.clientX : each.clientY);
    const gap = side ? parseFloat(getComputedStyle(list).columnGap) || 0 : 0;
    const span = (/** @type {HTMLElement} */ each) => (side ? each.offsetWidth + gap : each.offsetHeight);
    const from = [...list.children].indexOf(li);
    const done = new AbortController();
    let start = axis(event);
    handle.setPointerCapture(event.pointerId);
    dragging = true;
    li.classList.add("dragged");
    handle.addEventListener("pointermove", (moving) => {
      let delta = (axis(moving) - start) / scale.factor;
      const { previousElementSibling: before, nextElementSibling: after } = li;
      if (before instanceof HTMLElement && delta < -span(before) / 2) {
        li.after(before);
        start -= span(before) * scale.factor;
        delta += span(before);
      } else if (after instanceof HTMLElement && delta > span(after) / 2) {
        li.before(after);
        start += span(after) * scale.factor;
        delta -= span(after);
      }
      li.style.transform = `${side ? "translateX" : "translateY"}(${delta}px)`;
    }, { signal: done.signal });
    const dropped = () => {
      done.abort();
      dragging = false;
      li.style.transform = "";
      li.classList.remove("dragged");
      const to = [...list.children].indexOf(li);
      if (to === from) redraw();
      else move(li, to);
    };
    handle.addEventListener("pointerup", dropped, { signal: done.signal });
    handle.addEventListener("pointercancel", dropped, { signal: done.signal });
  });
  clear.addEventListener("click", () => {
    asked.returnValue = "";
    openModal(asked, () => (clear.hidden ? autoplay : clear));
  });
  asked.addEventListener("close", () => {
    if (asked.returnValue === "yes") told(send("clear", {}), t("queue.cleared"));
  });
  autoplay.addEventListener("click", () => {
    told(send("autoplay", { on: !mirror.state.autoplay?.on }));
  });
  mirror.subscribe(draw);
  draw();
}
