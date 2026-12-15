import { told } from "../../notice.js";
import { clock } from "../deck/air.js";
import { icon } from "../icons.js";
import { covered } from "../overlay.js";
import { refract } from "../refraction.js";
import "../sheen.js";

/** @import { LibraryRecord } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const QUICK_SECONDS = 15;
const QUICK_MOST_SECONDS = 120;
const SOUNDS = 9;
const FAN = ["trumpet", "clap", "smile"];
const FILLS = [{ scale: "0 1" }, { scale: "1 1" }];

/**
 * Whether a record is short enough to be a quick sound with no mark by hand.
 * @param {LibraryRecord} record
 */
export function short(record) {
  return (record.duration || Infinity) <= QUICK_SECONDS;
}

/**
 * Whether a record is a quick sound: short, or put in the quick sounds by hand.
 * @param {LibraryRecord} record
 */
export function quick(record) {
  return record.quick || short(record);
}

/**
 * The seconds a quick sound plays over the music: its length, up to QUICK_MOST_SECONDS, which a record put in by hand
 * plays at most. A record of no known length plays at most QUICK_MOST_SECONDS, and its bar fills over that time.
 * @param {LibraryRecord} record
 */
function playsFor(record) {
  return Math.min(record.duration ?? QUICK_MOST_SECONDS, QUICK_MOST_SECONDS);
}

/**
 * The time a quick sound shows: the seconds it plays, as m:ss, when its length is known, else nothing.
 * @param {LibraryRecord} record
 */
function timeOf(record) {
  return record.duration ? clock(playsFor(record)) : "";
}

/**
 * What a quick sound shows under the mouse on the desk: its whole title, and its time when it shows one.
 * @param {LibraryRecord} record
 */
function tip(record) {
  const time = timeOf(record);
  return time ? `${record.title} (${time})` : record.title;
}

/**
 * The quick sounds, as the approved prototype of the glass desk draws them: the first SOUNDS records of the shelf that
 * are quick sounds, in the order they were added to the shelf. Each is a pill of glass with the sheen that holds its
 * number, its icon, or the music note while it has none, its name and the time it plays, which piece.css shows where
 * the prototype does, and plays it over the music on a click, or on the digit key of its number anywhere on the page,
 * once per press and with no Ctrl, Alt or Windows key held, unless something covers the page or the key went to a
 * text field. While it plays it lights, and a bar under it fills over that time from when it came at the end of the
 * sounds on top of the playback, past what they held before, and ends when it leaves them. Its ⋯ asks for the menu of
 * its record with ritmelli:record-menu. Add sound, with no sound or while there are fewer than SOUNDS, opens the
 * search. When a control that has the focus hides, the focus goes to the play of its sound, or else to the last
 * control the piece still shows.
 * On the phone each pill is the pill of glass of the approved prototype of the phone, and shows the short title of its
 * record, or its title while it has none. The pills lie in a strip that scrolls sideways, and each pill holds in
 * --overhang how far its right end reaches past the right end of the strip, for piece.css to fade it, measured again
 * when the strip scrolls and when the strip or a pill changes size, as when the pane of the player shows again. A pill
 * whose play takes the focus from the keyboard scrolls whole into the strip, as the browser leaves a pill it shows in
 * part where it is; a tap does not scroll the strip under the finger.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, mirror, t }) {
  const phone = mirror.role === "phone";
  const style = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), style));
  root.innerHTML = `<h2>${t("quick.title")}</h2><div class="list"><p class="hint">${icon("keyboard")}<span></span></p>
<div class="sounds"><button type="button" class="add sheen"><span class="plus">+</span><span class="name">${t("quick.add")}</span>
<span class="time">${t("quick.add_from")}</span></button></div></div>
<div class="empty"><div class="fan">${FAN.map((name) => `<span>${icon(name)}</span>`).join("")}</div>
<h3>${t("quick.first")}</h3><p>${t("quick.first_hint")}</p>
<button type="button" class="first-add">${icon("plus")}<span>${t("quick.add")}</span></button><p class="keys">${t("quick.keys")}</p></div>`;
  const [list, hint, sounds, empty] = ["list", "hint > span", "sounds", "empty"].map(
    (name) => /** @type {HTMLElement} */ (root.querySelector(`.${name}`)),
  );
  const slots = Array.from({ length: SOUNDS }, (_, at) => {
    const slot = Object.assign(document.createElement("div"), { className: "sound glass-pill sheen", hidden: true });
    slot.innerHTML = `<button type="button" class="play" aria-keyshortcuts="${at + 1}"><kbd>${at + 1}</kbd><span class="drawing"></span><span class="name"></span>
<span class="time"></span></button><button type="button" class="more" aria-expanded="false">${icon("more")}</button>
<span class="bar"><span></span></span>`;
    refract(slot, phone ? "phone-pill" : "pill");
    return slot;
  });
  sounds.prepend(...slots);
  if (phone) {
    const fade = () => {
      const edge = sounds.getBoundingClientRect().right;
      for (const slot of slots) slot.style.setProperty("--overhang", `${slot.getBoundingClientRect().right - edge}px`);
    };
    sounds.addEventListener("scroll", fade);
    const sized = new ResizeObserver(fade);
    for (const each of [sounds, ...slots]) sized.observe(each);
    sounds.addEventListener("focusin", ({ target }) => {
      if (target instanceof Element && target.matches(":focus-visible")) {
        target.closest(".sound")?.scrollIntoView({ block: "nearest", inline: "nearest" });
      }
    });
  }
  /** @type {(Animation | undefined)[]} */
  const bars = [];
  /** @type {Map<string, number>} */
  const started = new Map();
  /** @type {string[]} */
  let playing = [];
  let drawn = "";

  /**
   * @param {HTMLElement} slot
   * @param {string} name
   */
  const part = (slot, name) => /** @type {HTMLElement} */ (slot.querySelector(`.${name}`));
  /** @param {Element} from */
  const keep = (from) => {
    const shown = [...root.querySelectorAll("button")].filter((each) => each.checkVisibility());
    (shown.find((each) => each === from.closest(".sound")?.querySelector(".play")) ?? shown.at(-1))?.focus();
  };

  function draw() {
    const shown = (mirror.state.library?.shelf ?? []).filter(quick).slice(0, SOUNDS);
    const focused = document.activeElement;
    const fields = JSON.stringify(shown.map((each) => [each.id, each.title, each.short_title, each.icon, each.duration]));
    if (fields !== drawn) {
      drawn = fields;
      slots.forEach((slot, at) => {
        const each = shown.at(at);
        slot.hidden = !each;
        if (!each) return;
        slot.dataset.id = each.id;
        part(slot, "drawing").innerHTML = icon(each.icon);
        part(slot, "name").textContent = (phone && each.short_title) || each.title;
        part(slot, "time").textContent = timeOf(each);
        if (root.closest(".desk")) part(slot, "play").title = tip(each);
        part(slot, "play").setAttribute("aria-label", t("quick.play", { title: each.title }));
        part(slot, "more").setAttribute("aria-label", t("quick.more", { title: each.title }));
      });
      hint.textContent = t("quick.hint", { n: shown.length });
      list.hidden = !shown.length;
    }
    empty.hidden = mirror.rev < 0 || shown.length > 0;
    if (focused instanceof HTMLElement && root.contains(focused) && !focused.checkVisibility()) keep(focused);
    const before = playing;
    const now = performance.now();
    playing = (mirror.state.playback?.on_top ?? []).map(({ ref }) => ref);
    let kept = 0;
    for (const ref of before) if (ref === playing[kept]) kept += 1;
    for (const ref of playing.slice(kept)) started.set(ref, now);
    slots.forEach((slot, at) => {
      const each = shown.at(at);
      const ref = each ? `shelf:${each.id}` : "";
      const since = playing.includes(ref) ? started.get(ref) : undefined;
      const key = since === undefined ? "" : `${ref} ${since}`;
      slot.toggleAttribute("data-playing", Boolean(key));
      if ((bars[at]?.id ?? "") === key) return;
      bars[at]?.cancel();
      bars[at] = undefined;
      if (!each || since === undefined) return;
      const bar = part(slot, "bar > span").animate(FILLS, { duration: playsFor(each) * 1000, fill: "forwards" });
      bar.id = key;
      bar.currentTime = now - since;
      bars[at] = bar;
    });
  }

  root.addEventListener("click", (event) => {
    const button = event.target instanceof Element ? event.target.closest("button") : null;
    const id = button?.closest(".sound")?.getAttribute("data-id");
    if (button?.matches(".add, .first-add")) document.dispatchEvent(new Event("ritmelli:open-search"));
    else if (id && button?.matches(".more")) {
      event.preventDefault();
      button.dispatchEvent(new CustomEvent("ritmelli:record-menu", { bubbles: true, detail: { id } }));
    } else if (id) told(send("play", { id, on_top: true }));
  });
  root.addEventListener("focusout", (event) => {
    if (!event.relatedTarget && event.target instanceof Element && !event.target.checkVisibility()) keep(event.target);
  });
  document.addEventListener("keydown", (event) => {
    const slot = slots[Number(event.key) - 1];
    const id = slot?.hidden ? undefined : slot?.dataset.id;
    const held = event.ctrlKey || event.metaKey || event.altKey;
    if (!id || event.repeat || held || covered(event.target)) return;
    event.preventDefault();
    told(send("play", { id, on_top: true }));
  });
  mirror.subscribe(draw);
  draw();
}
