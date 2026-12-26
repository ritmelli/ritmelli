const mark = /** @type {HTMLMetaElement | null} */ (document.querySelector('meta[name="ritmelli-pictures"]'));
const pairs = mark && Array.from(mark.content.matchAll(/([^\s=]+)=(\S+)/g), ([, from, to]) => ({ from, to }));

/**
 * The address the page loads a picture from. A page served from another place may load only what that place serves, so
 * the mark ritmelli-pictures of its index gives FROM=TO pairs, with a space between them: the start of an address, and
 * what takes its place. With the mark, an address that starts with no FROM gives null: its cover is the drawn one, and
 * the page asks nobody for it. Without the mark, as in the app, an address stays as it is.
 * @param {string} src
 */
export function pictured(src) {
  if (!pairs) return src;
  const pair = pairs.find(({ from }) => src.startsWith(from));
  return pair ? pair.to + src.slice(pair.from.length) : null;
}
