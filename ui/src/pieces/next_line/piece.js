import { bolded } from "../bold.js";
import { clock, comingIn, crossed, position, since } from "../deck/air.js";
import { pressUnderFinger } from "../press.js";

/** @import { Tools } from "../../main.js" */

const SHAPE = `<button type="button"><svg class="wave" viewBox="0 0 20 20" fill="none" stroke="currentColor"
stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M2 9v2M6 6v8M10 2v16M14 5v10M18 8v4"/></svg>
<span class="lead"></span> <span class="title"></span> <span class="right"></span><svg class="go" viewBox="0 0 12 12"
fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"
aria-hidden="true"><path d="M4 2l4 4-4 4"/></svg></button>`;

const sheet = Object.assign(document.createElement("link"), {
  rel: "stylesheet",
  href: new URL("piece.css", import.meta.url).href,
});
document.head.append(sheet);
await new Promise((done) => {
  sheet.onload = sheet.onerror = done;
});

/**
 * What the line says, or null when it leaves. While the next track crosses in: the track on air and how far the
 * crossfader went, also with the queue empty, since the track that came in already left it. Else the first entry of
 * the queue, with Repeating while repeat holds the track on air, else the time to the transition planned, SYNC for one
 * on the beat and FADE for one by the volume, and nothing at the right while none is planned.
 * @param {Tools["mirror"]} mirror
 * @param {Tools["t"]} t
 */
function lineOf(mirror, t) {
  const { playback, queue, transition } = mirror.state;
  const done = transition?.stage === "overlap" ? transition.done : null;
  const share = done ? crossed(done, since(done, position(mirror))) : null;
  if (share !== null) {
    const right = `<b>${Math.round(share * 100)}%</b>`;
    return { lead: t("next_line.crossing"), title: playback?.track?.title ?? "", right };
  }
  const next = queue?.items[0];
  if (!next) return null;
  const coming = comingIn(mirror);
  const right = playback?.repeat ? t("next_line.repeating")
    : coming ? t(coming.beat ? "next_line.sync_in" : "next_line.fade_in", { time: clock(coming.seconds) })
    : "";
  return { lead: t("next_line.up_next"), title: next.title, right };
}

/**
 * The next line of the player, under the transport: a button with no box that says what comes next and when it comes
 * in, or what crosses in and how far. The layout opens the queue on a tap. While the page shows, it draws again with
 * each state and each meter, the only two that move the second of the track on air, and only when what it says
 * changed: a page that comes back into view connects again, and its first state draws it. The line leaves while the
 * queue is empty and no track crosses in, and a focus it held goes to Queue of the button row, which opens what it did.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { mirror, t }) {
  root.innerHTML = SHAPE;
  /** @param {string} selector */
  const pick = (selector) => /** @type {HTMLElement} */ (root.querySelector(selector));
  const [button, lead, title, right] = ["button", ".lead", ".title", ".right"].map(pick);
  button.title = t("next_line.open");
  let drawn = "";

  function draw() {
    const line = lineOf(mirror, t);
    const now = JSON.stringify(line);
    if (now === drawn) return;
    drawn = now;
    if (!line && root.contains(document.activeElement)) {
      /** @type {HTMLElement} */ (document.querySelector("#buttons [data-pane=queue]")).focus();
    }
    root.hidden = !line;
    if (!line) return;
    lead.textContent = line.lead;
    title.textContent = line.title;
    right.replaceChildren(...bolded(line.right));
    right.hidden = !line.right;
  }

  function shown() {
    if (!document.hidden) draw();
  }

  pressUnderFinger(root, "button");
  mirror.subscribe(shown);
  mirror.hear(shown);
  draw();
}
