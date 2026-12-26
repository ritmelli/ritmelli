import { noReply } from "../send.js";

/** @import { Commands } from "../contract.js" */
/** @import { Page } from "../mirror.js" */
/** @import { Reply } from "../send.js" */

/**
 * The transport of a page that the app serves: each command is a POST, and /api/events streams what the mirror shows.
 */

const ERROR_STATUS = "send.error_status";
const ANSWER_MS = 4000;

/**
 * @param {Response} response
 * @returns {Reply}
 */
function notJson(response) {
  if (response.ok) return { ok: true, rev: -1, data: null };
  const params = { status: String(response.status) };
  return { ok: false, rev: -1, error: { key: ERROR_STATUS, params, text: ERROR_STATUS } };
}

/**
 * Sends a command. It never rejects: no reply comes back as a refusal, with the key NO_REPLY.
 * @template {keyof Commands} Name
 * @param {Name} name
 * @param {Commands[Name]["args"]} args
 * @returns {Promise<Reply>}
 */
export async function command(name, args) {
  try {
    const response = await fetch(`/api/command/${name}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(args),
    });
    return await response.json().catch(() => notJson(response));
  } catch {
    return noReply();
  }
}

/** Whether the app answers a small request within ANSWER_MS. */
export async function answers() {
  const asked = new AbortController();
  const limit = setTimeout(() => asked.abort(), ANSWER_MS);
  try {
    return (await fetch("/api/contract", { method: "HEAD", cache: "no-store", signal: asked.signal })).ok;
  } catch {
    return false;
  } finally {
    clearTimeout(limit);
  }
}

/** @param {MessageEvent<string>} event */
function frozen(event) {
  return JSON.parse(event.data, (_, value) => Object.freeze(value));
}

/**
 * Opens the connection that writes the mirror, and returns what closes it.
 * @param {Page} page
 */
export function open(page) {
  const source = new EventSource("/api/events");
  source.addEventListener("open", page.reached);
  source.addEventListener("error", page.lost);
  source.addEventListener("caps", (event) => page.caps(frozen(event)));
  source.addEventListener("state", (event) => page.state(frozen(event)));
  source.addEventListener("meter", (event) => page.meter(frozen(event)));
  source.addEventListener("disconnected", () => location.reload());
  return () => source.close();
}
