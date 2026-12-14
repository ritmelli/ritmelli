import { said } from "../../texts.js";
import { bolded } from "../bold.js";
import { openModal } from "../overlay.js";

/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */
/** @import { PairingPhone } from "../../contract.js" */
/** @typedef {{url: string | null, code: string | null, burned: boolean, qr: readonly string[]}} Pairing */

const DIGITS = 6;
const QR_PX = 220;
const QR_MIN_PX = 3;
const QR_BORDER = 4;
const SCREEN = `<form class="screen dialog" novalidate>
<h2 data-text="pairing.connect_title"></h2>
<p data-text="pairing.how_to"></p>
<label><span data-text="pairing.code_label"></span>
<input type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="7" spellcheck="false"></label>
<p class="message" role="status"></p>
<button class="send" type="submit" data-text="pairing.connect"></button>
</form>`;
const PHONE = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><rect x="6.5" y="2.5" width="11" height="19" rx="2"/><path d="M10.5 18.5h3"/></svg>`;
const PANEL = `<button id="pairing-open" type="button">${PHONE}<span data-text="pairing.open"></span></button>
<dialog aria-labelledby="pairing-title"><form method="dialog">
<h2 id="pairing-title" data-text="pairing.title"></h2>
<p class="no-network" data-text="pairing.no_network" hidden></p>
<div class="pair" hidden><div class="qr"></div><div class="steps">
<p class="step" data-text="pairing.scan"></p>
<p class="step open"></p>
<p class="step code"></p>
<p class="blocked error" data-text="pairing.burned"></p>
<button class="new-code" type="button" data-text="pairing.new_code"></button>
</div></div>
<p class="message" role="status"></p>
<h3 data-text="pairing.phones"></h3>
<p class="none" data-text="pairing.no_phones"></p>
<ul></ul>
<button data-text="pairing.close"></button>
</form></dialog>`;

const sheet = Object.assign(document.createElement("link"), { rel: "stylesheet" });
sheet.href = new URL("piece.css", import.meta.url).href;
document.head.append(sheet);
const given = new URLSearchParams(location.search).get("pair");
if (given) history.replaceState(null, "", location.pathname + location.hash);

/**
 * @param {HTMLElement} root
 * @param {string} markup
 * @param {Tools["t"]} t
 */
function written(root, markup, t) {
  root.innerHTML = markup;
  for (const each of /** @type {NodeListOf<HTMLElement>} */ (root.querySelectorAll("[data-text]"))) {
    each.replaceChildren(...bolded(t(each.dataset.text ?? "")));
  }
  return (/** @type {string} */ selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
}

/**
 * @param {HTMLElement} line
 * @param {string} text
 */
function say(line, text, error = false) {
  line.textContent = text;
  line.classList.toggle("error", error);
}

/** @param {readonly string[]} rows */
function drawn(rows) {
  const side = rows.length + 2 * QR_BORDER;
  const px = Math.max(QR_MIN_PX, Math.floor((QR_PX * devicePixelRatio) / side)) / devicePixelRatio;
  const path = rows.flatMap((row, y) =>
    [...row.matchAll(/1+/g)].map(({ 0: run, index }) => `M${index + QR_BORDER} ${y + QR_BORDER}h${run.length}v1h-${run.length}z`));
  return `<svg width="${side * px}" height="${side * px}" viewBox="0 0 ${side} ${side}" shape-rendering="crispEdges" role="img">`
    + `<rect width="${side}" height="${side}" fill="#F4EFE6"/><path fill="#2A1812" d="${path.join("")}"/></svg>`;
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
function screen(root, { send, t }) {
  const pick = written(root, SCREEN, t);
  const input = /** @type {HTMLInputElement} */ (pick("input"));
  const message = pick(".message");
  const button = /** @type {HTMLButtonElement} */ (pick(".send"));

  /** @param {string} code */
  async function pair(code) {
    button.disabled = true;
    say(message, t("pairing.connecting"));
    const reply = await send("pair", { code, device: navigator.userAgent });
    if (reply.ok) return location.reload();
    button.disabled = false;
    say(message, said(reply.error), true);
  }

  pick("form").addEventListener("submit", (event) => {
    event.preventDefault();
    const code = input.value.replace(/\D/g, "");
    if (code.length !== DIGITS) return say(message, t("pairing.need_code"), true);
    input.blur();
    pair(code);
  });
  if (given) {
    input.value = given;
    pair(given);
  }
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
function panel(root, { send, mirror, t }) {
  const pick = written(root, PANEL, t);
  const dialog = /** @type {HTMLDialogElement} */ (pick("dialog"));
  const box = pick(".pair");
  const qr = pick(".qr");
  const message = pick(".message");
  /** @type {Pairing | null} */
  let view = null;
  let viewRev = -1;
  let listed = "";

  /** @param {Pairing} next */
  function paint(next) {
    view = next;
    pick(".no-network").hidden = next.url !== null;
    box.hidden = next.url === null;
    box.classList.toggle("burned", next.burned);
    pick(".open").replaceChildren(...bolded(t("pairing.or_open", { url: next.url ?? "" })));
    pick(".code").textContent = next.code;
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

  /** @param {string} iso */
  function when(iso) {
    const lang = document.documentElement.lang;
    return new Date(iso).toLocaleString(lang, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
  }

  /** @param {PairingPhone} phone */
  function row(phone) {
    const name = phone.name || t("pairing.device");
    const since = when(phone.since);
    const button = Object.assign(document.createElement("button"), {
      type: "button", textContent: t("pairing.disconnect"),
    });
    button.setAttribute("aria-label", t("pairing.disconnect_label", { name, when: since }));
    button.addEventListener("click", async () => {
      button.disabled = true;
      const reply = await send("disconnect", { id: phone.id });
      if (reply.ok) return say(message, t("pairing.disconnected"));
      button.disabled = false;
      say(message, said(reply.error), true);
    });
    const item = document.createElement("li");
    const seen = t("pairing.since", { when: since, seen: when(phone.seen) });
    item.append(
      Object.assign(document.createElement("b"), { textContent: name }),
      Object.assign(document.createElement("small"), { textContent: seen }),
      button,
    );
    return item;
  }

  function draw() {
    const pairing = mirror.state.pairing;
    const phones = pairing?.phones ?? [];
    if (dialog.open && view && mirror.rev >= viewRev && (pairing?.home_url ?? null) !== view.url) showPairing();
    if (dialog.open && view?.code && mirror.rev >= viewRev && !pairing?.code) {
      paint({ ...view, code: null, qr: [], burned: Boolean(pairing?.burned) });
      if (!pairing?.burned) showPairing();
    }
    const now = JSON.stringify(phones);
    if (now === listed) return;
    listed = now;
    pick(".none").hidden = phones.length > 0;
    pick("ul").replaceChildren(...phones.map(row));
  }

  const open = pick("#pairing-open");
  open.title = t("pairing.title");
  open.addEventListener("click", () => {
    say(message, "");
    openModal(dialog, open);
    showPairing();
  });
  pick(".new-code").addEventListener("click", async () => {
    if (await ask(send("new_code", {}))) say(message, "");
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
