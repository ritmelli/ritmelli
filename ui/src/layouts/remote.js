import { box as noticeBox } from "../notice.js";
import { mount as mix } from "../pieces/mix/piece.js";
import { mount as offline } from "../pieces/offline/piece.js";
import { mount as player } from "../pieces/player/piece.js";
import { PRESSABLE, pressUnderFinger } from "../pieces/press.js";
import { mount as queue } from "../pieces/queue/piece.js";
import { mount as request } from "../pieces/request/piece.js";

/** @import { Tools } from "../main.js" */

const PANES = { player: { player, mix }, queue: { request, queue } };
const SHEETS = ["remote.css", "../pieces/queue/piece.css", "../pieces/request/piece.css"];

document.head.append(...SHEETS.map((path) => Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL(path, import.meta.url).href,
})));
const links = [...document.head.querySelectorAll("link")].filter(({ rel, sheet }) => rel === "stylesheet" && !sheet);
await Promise.all(links.map((link) => new Promise((done) => {
  link.onload = link.onerror = done;
})));
await document.fonts.load("1rem Inter").catch(() => {});

/**
 * Lays out the page of the remote role in two panes: the player over the volume, and the field that asks for a song
 * over the queue. This module ends only once each sheet of the page came or failed, its own and those of the pieces, and
 * then the font drawn where the system has none of its own, so on a page that is ready neither moves a key away from
 * under a press. The queue and the request add their sheets only as they mount, so it adds them before. A sheet that
 * failed is not waited for: only one still on its way has no `sheet`. WebKit gives a tap on a box that takes no click to
 * a key near it, also one under the box, so the notice takes the click and does nothing with it. A notice can name a
 * song, so it leaves as a session ends, also one that ended with the page out of view. The two panes leave with the
 * state, by remote.css, until the next one. They leave last, once each piece drew and the card opened: nothing unseen
 * takes the focus that a piece moves, or that the card gives back.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  const place = (/** @type {string} */ id) => Object.assign(document.createElement("section"), { id });
  for (const [name, pieces] of Object.entries(PANES)) {
    const pane = root.appendChild(place(`pane-${name}`));
    for (const [id, piece] of Object.entries(pieces)) piece(pane.appendChild(place(id)), tools);
  }
  offline(root.appendChild(place("offline")), tools);
  pressUnderFinger(root, PRESSABLE);
  noticeBox.addEventListener("click", () => {});
  let ended = 0;
  tools.mirror.subscribe(() => {
    if (ended < tools.mirror.ended) noticeBox.hidden = true;
    ({ ended } = tools.mirror);
    if (tools.mirror.rev < 0) delete document.body.dataset.ready;
  });
}
