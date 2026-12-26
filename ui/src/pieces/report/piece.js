import { notice, noticeDone } from "../../notice.js";
import { openModal } from "../overlay.js";
import { refract } from "../refraction.js";

/** @import { Commands } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */
/** @import { Reply } from "../../send.js" */

const LONGEST = 1000;
const GIVE_UP_MS = 12000;
const NO_REPLY = "report.no_reply";

/**
 * The key Something went wrong and its dialog of floating glass: a field for what happened, which can stay empty, and
 * the report that goes with it. The app freezes the report before the dialog opens, so what the person reads is what
 * leaves, and only the Send of the dialog sends it. What the person wrote stays in the field until the app says it kept
 * the report. The key keeps the focus while it waits for the app. A reply that comes once the key is out of sight, as
 * with Audio devices closed meanwhile, opens nothing: a dialog inside a closed one shows nothing and holds the page.
 * The dialog takes its markup before it enters the page, since the parser drops a form written inside another form.
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, { send, t }) {
  const sheet = { rel: "stylesheet", href: new URL("piece.css", import.meta.url).href };
  document.head.append(Object.assign(document.createElement("link"), sheet));
  const open = Object.assign(document.createElement("button"), {
    id: "report-open",
    type: "button",
    className: "glass-key",
    textContent: t("report.open"),
  });
  const dialog = Object.assign(document.createElement("dialog"), { id: "report-dialog", className: "glass-floating compact scrolls" });
  dialog.setAttribute("aria-labelledby", "report-title");
  dialog.innerHTML = `<form method="dialog"><h2 id="report-title">${t("report.title")}</h2><div class="scroll">
<label>${t("report.said")} <textarea maxlength="${LONGEST}" aria-describedby="report-as-is" autofocus></textarea></label>
<p id="report-as-is">${t("report.as_is")}</p><p>${t("report.goes")}</p>
<details><summary>${t("report.all")}</summary><pre></pre></details></div>
<div class="choices"><button class="glass-key">${t("report.cancel")}</button>
<button class="glass-key" value="send">${t("report.send")}</button></div></form>`;
  const said = /** @type {HTMLTextAreaElement} */ (dialog.querySelector("textarea"));
  const details = /** @type {HTMLDetailsElement} */ (dialog.querySelector("details"));
  const all = /** @type {HTMLElement} */ (dialog.querySelector("pre"));
  let id = "";
  root.append(open, dialog);
  refract(dialog, "floating");

  /**
   * The reply of the app or, after GIVE_UP_MS with none, a refusal that asks to reopen it: an app that is stuck never
   * answers, not even that it took too long.
   * @template {keyof Commands} Name
   * @param {Name} name
   * @param {Commands[Name]["args"]} args
   */
  async function ask(name, args) {
    let timer = 0;
    /** @type {Promise<Reply>} */
    const silence = new Promise((done) => {
      const error = { key: NO_REPLY, params: {}, text: NO_REPLY };
      timer = setTimeout(done, GIVE_UP_MS, { ok: false, rev: -1, error });
    });
    open.ariaDisabled = "true";
    const reply = await Promise.race([send(name, args), silence]);
    clearTimeout(timer);
    open.ariaDisabled = null;
    if (!reply.ok) notice(reply.error);
    return reply;
  }

  open.addEventListener("click", async () => {
    if (open.ariaDisabled) return;
    const reply = await ask("draft_report", {});
    if (!reply.ok || !open.checkVisibility()) return;
    const report = /** @type {{id: string, text: string}} */ (reply.data);
    id = report.id;
    all.textContent = JSON.stringify(JSON.parse(report.text), null, 2);
    details.open = false;
    dialog.returnValue = "";
    openModal(dialog, open);
  });
  dialog.addEventListener("close", async () => {
    if (dialog.returnValue !== "send") return;
    const reply = await ask("send_report", { id, said: said.value });
    if (!reply.ok) return;
    said.value = "";
    noticeDone(t("report.kept"));
  });
}
