/** Video links accepted by Request. */
export const LINK =
  /(?:^|\s)(?:[^\s/]*\/\/)?(?=(?:[^\s/?#]*[^\w/?#-])?(?:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#])\S*?(?:[?&; ]v=|#!?v=|youtu\.be\/|shorts\/|embed\/)([A-Za-z0-9_-]{11})/i;

const ADDRESS =
  /^(?:(?:[^/]*\bhttps?:)?\/\/)?(?:[^/?#]*[^\w/?#-])?(?:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#]/i;
const API = /^https?:\/\/youtube\.googleapis\.com\//i;
const ROUTE = /^\/(?:live|v|e|embed|shorts)\/([\w-]{11})\/?(?:[?&;"]|$)/;

/** @param {string} path */
function watch(path) {
  const query = path.indexOf("?");
  if (query >= 0) return /(?:^|[&;])v=([\w-]{11})/.exec(path.slice(query + 1))?.[1];
}

/** The video of a pasted row, keeping the original address for playback.
 * @param {string} text
 */
export function pastedVideo(text) {
  for (const word of text.split(/\s+/)) {
    const address = (API.exec(word) ?? ADDRESS.exec(word))?.[0];
    if (!address) continue;
    const [path, fragment = ""] = word.slice(address.length - 1).split("#");
    if (address.toLowerCase().endsWith("youtu.be/")) {
      const short = /^\/([\w-]{11})/.exec(path)?.[1];
      if (short) return short;
    } else {
      const redirected = fragment.startsWith("/watch?") && watch(fragment);
      const route = ROUTE.exec(fragment) ?? ROUTE.exec(path);
      if (redirected || route) return redirected || route?.[1];
    }
    const video = watch(path) ?? /^!?v=([\w-]{11})/.exec(fragment)?.[1];
    if (video) return video;
  }
}
