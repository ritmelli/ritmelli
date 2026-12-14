import { bolded } from "../bold.js";

/** @import { Tools } from "../../main.js" */

/**
 * The writing both halves of the pairing share: the panel of the pc and the screen of a phone not yet paired.
 * @param {HTMLElement} root
 * @param {string} markup
 * @param {Tools["t"]} t
 */
export function written(root, markup, t) {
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
export function say(line, text, error = false) {
  line.textContent = text;
  line.classList.toggle("error", error);
}
