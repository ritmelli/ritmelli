import { said } from "../../texts.js";
import { refract } from "../refraction.js";
import { say, written } from "./written.js";

/** @import { Tools } from "../../main.js" */

/**
 * The screen of a phone not yet paired, on the public role. Six boxes take the code the pc shows and send it by
 * themselves SEND_MS after the last digit, so a digit taken back in that time sends nothing. Enter sends six digits at
 * once, and says fewer are not the code. The boxes are drawn under one transparent field, so the code of a text
 * message fills them all at once, and so does a pasted "482 915". As the boxes fill from the left, a tap anywhere on
 * them puts the caret after the last digit, on click, since a tap places the caret after its pointerup. The field is
 * read-only only while a code is out. A refused code clears the boxes and keeps the focus, and the field never stays
 * locked, not even at the block: only the pc makes a new code, and this page cannot see it, so the next code typed is
 * for the pc to judge. A link with ?pair= pairs with no typing, as the QR code of the pc gives it. The capsule at the
 * top names the pc, and its dot turns grey while the app is out of reach.
 */

const DIGITS = 6;
const SEND_MS = 280;
const MARKUP = `<form class="screen" novalidate>
<img class="app-icon" src="src/app-icon/256.png" alt="">
<p class="wordmark">Ritmelli</p>
<p class="glass-floating capsule"><span class="dot"></span><span class="network"></span></p>
<h1 data-text="pairing.connect_title"></h1>
<p class="how" data-text="pairing.how_to"></p>
<div class="boxes"><input type="text" inputmode="numeric" autocomplete="one-time-code" spellcheck="false">
${'<span class="box" aria-hidden="true"></span>'.repeat(DIGITS)}</div>
<p class="message" role="status"></p>
<details><summary data-text="pairing.where"></summary><p data-text="pairing.where_text"></p></details>
</form>`;

/** @param {string} text */
function digitsOf(text) {
  return text.replace(/\D/g, "").slice(0, DIGITS);
}

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function screen(root, { send, mirror, t }) {
  const sheet = { rel: "stylesheet", href: new URL("screen.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), sheet));
  const pick = written(root, MARKUP, t);
  const input = /** @type {HTMLInputElement} */ (pick("input"));
  const boxes = [...root.querySelectorAll(".box")];
  const message = pick(".message");
  const capsule = pick(".capsule");
  const given = new URLSearchParams(location.search).get("pair");
  let timer = 0;
  input.setAttribute("aria-label", t("pairing.code_label"));
  refract(capsule, "floating");

  function place() {
    const name = mirror.state.pairing?.pc_name;
    pick(".network").textContent = name ? t("pairing.home_network", { name }) : t("pairing.home_network_only");
    capsule.classList.toggle("away", !mirror.online);
  }

  function draw() {
    const typed = input.value;
    const focused = document.activeElement === input;
    boxes.forEach((box, at) => {
      box.textContent = typed[at];
      box.classList.toggle("focus", focused && at === typed.length);
    });
  }

  /**
   * A screen reader can announce the line at each write, so a text it already has is not written again. The errors go
   * straight through say: Enter pressed again says them again.
   * @param {string} key
   */
  function sayOnce(key) {
    const text = t(key);
    if (message.textContent !== text) say(message, text);
  }

  /** @param {string} code */
  async function pair(code) {
    input.readOnly = true;
    sayOnce("pairing.connecting");
    const reply = await send("pair", { code, device: navigator.userAgent });
    if (reply.ok) return location.reload();
    input.readOnly = false;
    input.value = "";
    say(message, said(reply.error), true);
    input.focus();
    draw();
  }

  input.addEventListener("input", () => {
    input.value = digitsOf(input.value);
    const full = input.value.length === DIGITS;
    clearTimeout(timer);
    if (full) timer = setTimeout(() => pair(input.value), SEND_MS);
    sayOnce(full ? "pairing.connecting" : "pairing.auto");
    draw();
  });
  input.addEventListener("click", () => input.setSelectionRange(DIGITS, DIGITS));
  input.addEventListener("focus", draw);
  input.addEventListener("blur", draw);
  pick("form").addEventListener("submit", (event) => {
    event.preventDefault();
    if (input.readOnly) return;
    if (input.value.length < DIGITS) return say(message, t("pairing.need_code"), true);
    clearTimeout(timer);
    pair(input.value);
  });
  mirror.subscribe(place);
  place();
  if (given) {
    history.replaceState(null, "", location.pathname + location.hash);
    input.value = given;
    pair(given);
  } else {
    say(message, t("pairing.auto"));
  }
  draw();
}
