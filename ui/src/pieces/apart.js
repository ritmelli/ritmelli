/**
 * A name that other people wrote, set apart so its writing direction does not reach the words around it. The marks of
 * direction inside it go, since one of them can end that.
 * @param {string} name
 */
export function apart(name) {
  return `\u2068${name.replace(/\p{Bidi_Control}/gu, "")}\u2069`;
}
