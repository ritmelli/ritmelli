import { said } from "../../texts.js";
import { icon } from "../icons.js";
import { openModal } from "../overlay.js";
import { partOf } from "../part.js";
import { refract } from "../refraction.js";
import "../sheen.js";
import { when } from "../when.js";
import { screen } from "./screen.js";
import { say, written } from "./written.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */
/** @import { PairingPhone } from "../../contract.js" */
/** @typedef {{url: string | null, code: string | null, burned: boolean, qr: readonly string[]}} Pairing */

const QR_PX = 220;
const QR_MIN_PX = 3;
const QR_BORDER = 4;
const BLOCK = 3;
const COPIED_MS = 1400;
const PANEL = `<button id="pairing-open" class="sheen" type="button">${icon("phone")}<span class="sr" data-text="pairing.open"></span></button>
<dialog class="glass-floating scrolls" aria-labelledby="pairing-title"><form method="dialog">
<div class="head"><h2 id="pairing-title" data-text="pairing.title"></h2><button class="close">${icon("x")}</button></div>
<div class="scroll">
<p class="no-network" data-text="pairing.no_network" hidden></p>
<div class="pair" hidden>
<div class="qr"></div>
<p class="hint" data-text="pairing.hint"></p>
<p class="code"><span></span><span></span></p>
<p class="blocked error" data-text="pairing.burned"></p>
<button class="new-code" type="button" data-text="pairing.new_code"></button>
<button class="address" type="button"><span></span>${icon("copy")}</button>
</div>
<p class="message" role="status"></p>
<section class="phones"><h3 data-text="pairing.phones"></h3><p class="none" data-text="pairing.no_phones"></p><ul></ul></section>
</div>
</form></dialog>`;

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);

/** @param {readonly string[]} rows */
function drawn(rows) {
  const side = rows.length + 2 * QR_BORDER;
  const px = Math.max(QR_MIN_PX, Math.floor((QR_PX * devicePixelRatio) / side)) / devicePixelRatio;
  const path = rows.flatMap((row, y) =>
    [...row.matchAll(/1+/g)].map(({ 0: run, index }) => `M${index + QR_BORDER} ${y + QR_BORDER}h${run.length}v1h-${run.length}z`));
  return `<svg width="${side * px}" height="${side * px}" viewBox="0 0 ${side} ${side}" shape-rendering="crispEdges" role="img">`
    + `<rect width="${side}" height="${side}" fill="white"/><path fill="#0B111E" d="${path.join("")}"/></svg>`;
}

/**
 * The pairing of the pc, in a dialog of floating glass: the QR code, the code in two blocks of three digits, and the
 * address of the app on the home network, which a click copies. Under them, the paired phones, each with Disconnect, and
 * a green dot with Connected now on each phone whose page is in view now. A blocked code hides the hint, the QR code, the
 * code and the address, and shows the button for a new code; the focus on the address or on that button moves to the
 * other as they swap, and to the close button when the pc leaves the home network and both hide. A pressed Disconnect
 * keeps the focus while it waits. As the list of phones is drawn again, the focus on a Disconnect stays on the row of
 * its phone, or moves to the row that took its place, or to the row above when it was the last one, or to the close
 * button when no phone is left. The name of its button is for a screen reader alone, so the mount checks that it is
 * there: an empty one would show nothing wrong.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
function panel(root, { send, mirror, t }) {
  const pick = written(root, PANEL, t);
  const dialog = /** @type {HTMLDialogElement} */ (pick("dialog"));
  const box = pick(".pair");
  const qr = pick(".qr");
  const message = pick(".message");
  const close = pick(".close");
  const newCode = pick(".new-code");
  const copy = pick(".address");
  const address = pick(".address span");
  const list = pick("ul");
  /** @type {Pairing | null} */
  let view = null;
  let viewRev = -1;
  let listed = "";
  let url = "";
  let copied = 0;
  close.setAttribute("aria-label", t("pairing.close"));
  copy.title = t("pairing.copy");
  refract(dialog, "floating");

  function showAddress() {
    address.textContent = url && new URL(url).host;
  }

  /** @param {Pairing} next */
  function paint(next) {
    const held = document.activeElement;
    view = next;
    url = next.url ?? "";
    pick(".no-network").hidden = next.url !== null;
    box.hidden = next.url === null;
    box.classList.toggle("burned", next.burned);
    const [shown, hidden] = next.burned ? [newCode, copy] : [copy, newCode];
    if (held === hidden) shown.focus();
    if (box.hidden && box.contains(held)) close.focus();
    const [first, second] = pick(".code").children;
    first.textContent = next.code?.slice(0, BLOCK) ?? "";
    second.textContent = next.code?.slice(BLOCK) ?? "";
    showAddress();
    qr.innerHTML = next.qr.length ? drawn(next.qr) : "";
    qr.querySelector("svg")?.setAttribute("aria-label", t("pairing.qr"));
  }

  /**
   * @param {Promise<Reply>} asked
   * @returns {Promise<boolean>}
   */
  async function ask(asked) {
    viewRev = Infinity;
    const reply = await asked;
    if (reply.ok) {
      viewRev = reply.rev;
      paint(/** @type {Pairing} */ (reply.data));
      return true;
    }
    if (reply.error.key === "kernel.superseded") return showPairing();
    say(message, said(reply.error), true);
    return false;
  }

  function showPairing() {
    return ask(send("show_pairing", { path: location.pathname }));
  }

  /**
   * @param {PairingPhone} phone
   * @param {boolean} online
   */
  function row(phone, online) {
    const name = phone.name || t("pairing.device");
    const button = Object.assign(document.createElement("button"), {
      type: "button", textContent: t("pairing.disconnect"),
    });
    button.setAttribute("aria-label", t("pairing.disconnect_label", { name, when: when(phone.since) }));
    button.addEventListener("click", async () => {
      if (button.ariaDisabled) return;
      button.ariaDisabled = "true";
      const reply = await send("disconnect", { id: phone.id });
      if (reply.ok) return say(message, t("pairing.disconnected"));
      button.ariaDisabled = null;
      say(message, said(reply.error), true);
    });
    const words = document.createElement("div");
    words.append(Object.assign(document.createElement("b"), { textContent: name }));
    if (online) words.append(Object.assign(document.createElement("span"), { className: "online", textContent: t("pairing.online") }));
    const label = Object.assign(document.createElement("div"), { className: "phone", innerHTML: icon("phone") });
    label.append(words);
    const item = document.createElement("li");
    item.dataset.id = phone.id;
    item.append(label, button);
    return item;
  }

  function draw() {
    const pairing = mirror.state.pairing;
    const phones = pairing?.phones ?? [];
    const online = pairing?.online ?? [];
    if (dialog.open && view && mirror.rev >= viewRev && (pairing?.home_url ?? null) !== view.url) showPairing();
    if (dialog.open && view?.code && mirror.rev >= viewRev && !pairing?.code) {
      paint({ ...view, code: null, qr: [], burned: Boolean(pairing?.burned) });
      if (!pairing?.burned) showPairing();
    }
    const now = JSON.stringify(phones.map(({ id }) => [id, online.includes(id)]));
    if (now === listed) return;
    listed = now;
    pick(".none").hidden = phones.length > 0;
    const focused = document.activeElement;
    const held = focused && list.contains(focused) ? focused.closest("li") : null;
    const at = held ? [...list.children].indexOf(held) : -1;
    list.replaceChildren(...phones.map((phone) => row(phone, online.includes(phone.id))));
    const rows = /** @type {HTMLElement[]} */ ([...list.children]);
    const same = rows.find((each) => each.dataset.id === held?.dataset.id);
    if (held) ((same ?? rows[Math.min(at, rows.length - 1)])?.querySelector("button") ?? close).focus();
  }

  const open = pick("#pairing-open");
  partOf(open, ":scope > [data-text]");
  open.title = t("pairing.title");
  open.addEventListener("click", () => {
    say(message, "");
    openModal(dialog, open);
    showPairing();
  });
  newCode.addEventListener("click", async () => {
    if (await ask(send("new_code", {}))) say(message, "");
  });
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(url);
    } catch {
      return say(message, t("pairing.not_copied"), true);
    }
    address.textContent = t("pairing.copied");
    clearTimeout(copied);
    copied = setTimeout(showAddress, COPIED_MS);
  });
  mirror.subscribe(draw);
  draw();
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  (tools.mirror.role === "public" ? screen : panel)(root, tools);
}
