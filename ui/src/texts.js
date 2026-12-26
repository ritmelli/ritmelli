/** @import { Message } from "./contract.js" */
/** @typedef {Readonly<Record<string, string | number>>} Params */

const LANGS = ["en", "pt"];
const recorded = Reflect.get(globalThis, Symbol.for("ritmelli.missingTexts"));
/** @type {Set<string> | null} */
const missing = recorded instanceof Set ? recorded : null;

const lang = navigator.languages
  .map((code) => code.slice(0, 2).toLowerCase())
  .find((code) => LANGS.includes(code)) ?? "en";
/** @type {Readonly<Record<string, string>>} */
const texts = await fetch(new URL(`../texts/${lang}.json`, import.meta.url)).then((reply) => reply.json()).catch((cause) => {
  throw Object.assign(new Error("the texts did not load", { cause }), { name: "LoadError" });
});
document.documentElement.lang = lang;

/**
 * @param {string} text
 * @param {Params} params
 */
function fill(text, params) {
  return text.replace(/\{(\w+)\}/g, (whole, name) => (Object.hasOwn(params, name) ? String(params[name]) : whole));
}

/**
 * @param {string} key
 * @param {Params} [params]
 */
export function t(key, params = {}) {
  if (Object.hasOwn(texts, key)) return fill(texts[key], params);
  missing?.add(key);
  return fill(key, params);
}

/**
 * @param {Message} error
 * @returns {string}
 */
export function said(error) {
  if (!Object.hasOwn(texts, error.key)) return error.text;
  const params = Object.entries(error.params).map(([name, value]) => [
    name,
    typeof value === "string" ? value : said(value),
  ]);
  return fill(texts[error.key], Object.fromEntries(params));
}
