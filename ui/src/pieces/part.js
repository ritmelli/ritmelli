/**
 * A part of a piece that its mount returns, by its selector. It throws when the markup of the piece lacks the part: the
 * mount then stops and the page never gets ready, where a null could fail only later, in the layout.
 * @param {HTMLElement} root
 * @param {string} selector
 */
export function partOf(root, selector) {
  const part = root.querySelector(selector);
  if (part instanceof HTMLElement) return part;
  throw new Error(`#${root.id} has no ${selector}`);
}
