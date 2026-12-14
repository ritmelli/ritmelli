/** @import { Tools } from "../main.js" */

/**
 * A number in a text: the text of one for 1 and the text of many for any other number, with the number written as the
 * language of the page writes it.
 * @param {Tools["t"]} t
 * @param {number} n
 * @param {string} one
 * @param {string} many
 */
export function counted(t, n, one, many) {
  return t(n === 1 ? one : many, { n: n.toLocaleString(document.documentElement.lang) });
}
