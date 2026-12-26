import { said } from "../../texts.js";
import { icon } from "../icons.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";
import { when } from "../when.js";

/** @import { Tools } from "../../main.js" */
/** @typedef {{id: string, at: string, sent: boolean, text: string}} Report */

const DIALOG = `<form method="dialog">
<header><h2 id="sent-reports-title"></h2><button class="glass-key close">${icon("x")}</button></header>
<div class="scroll"><p role="status"></p><div></div></div></form>`;
const ROW = "<summary><b></b><small></small></summary><p><span></span> <code></code></p><pre></pre>";

/**
 * The key See what was sent and its dialog: the last reports that left the PC and the ones still waiting to leave, from
 * the newest to the oldest. A row opens to the code of its report, which one click selects whole, and to its whole
 * JSON. While the app has not answered, and when it refuses, a line says so in place of the list, so neither looks like
 * a list with no report. A late reply to an opening before the last one changes nothing.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, t }) {
  const style = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), style));
  const open = Object.assign(document.createElement("button"), {
    type: "button", className: "glass-key", textContent: t("sent_reports.open"),
  });
  const dialog = Object.assign(document.createElement("dialog"), { id: "sent-reports", className: "glass-floating scrolls" });
  dialog.setAttribute("aria-labelledby", "sent-reports-title");
  dialog.innerHTML = DIALOG;
  const [title, close, line, list] = dialog.querySelectorAll("h2, button, p, .scroll > div");
  let openings = 0;
  title.textContent = t("sent_reports.title");
  close.setAttribute("aria-label", t("sent_reports.close"));
  root.append(open, dialog);
  refract(dialog, "floating");

  /** @param {Report} report */
  function row({ id, at, sent, text }) {
    const report = JSON.parse(text);
    const each = Object.assign(document.createElement("details"), { innerHTML: ROW });
    const [state, maker, label, code, all] = each.querySelectorAll("b, small, span, code, pre");
    state.textContent = sent ? t("sent_reports.sent", { when: when(at) }) : t("sent_reports.waiting");
    maker.textContent = t(report.by_person ? "sent_reports.by_person" : "sent_reports.by_app");
    label.textContent = t("sent_reports.code");
    code.textContent = id;
    all.textContent = JSON.stringify(report, null, 2);
    return each;
  }

  open.addEventListener("click", async () => {
    const opening = (openings += 1);
    list.replaceChildren();
    line.textContent = t("sent_reports.reading");
    openModal(dialog, open);
    const reply = await send("list_reports", {});
    if (opening !== openings) return;
    if (!reply.ok) {
      line.textContent = t("sent_reports.failed", { reason: said(reply.error) });
      return;
    }
    const { reports } = /** @type {{reports: Report[]}} */ (reply.data);
    line.textContent = reports.length ? "" : t("sent_reports.none");
    list.replaceChildren(...reports.sort((a, b) => Date.parse(b.at) - Date.parse(a.at)).map(row));
  });
}
