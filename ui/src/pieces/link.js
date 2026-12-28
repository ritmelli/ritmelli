const VIDEO = /([\w-]{11})/.source;

/** Video links accepted by Request. */
export const LINK = new RegExp(
  /(?:^|\s)(?:[^\s/]*\/\/)?(?=(?:[^\s/?#]*[^\w/?#-])?(?:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#])\S*?(?:[?&; ]v=|#!?v=|youtu\.be\/|shorts\/|embed\/)/.source + VIDEO,
  "i",
);

const ADDRESS =
  /^(?:(?:[^/]*\bhttps?:)?\/\/)?(?:[^/?#]*[^\w/?#-])?(?:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#]/i;
const API = /^https?:\/\/youtube\.googleapis\.com\//i;
const ROUTE = new RegExp(/^\/(?:live|v|e|embed|shorts)\//.source + VIDEO + /\/?(?:[?&;"]|$)/.source);
const SHORT = new RegExp("^/" + VIDEO);
const QUERY = new RegExp(/(?:^|[&;])v=/.source + VIDEO);
const WATCH = /^\/watch(?:\/|\.php|_popup)?\?/;

/** @param {string} path */
function watch(path) {
  const query = path.indexOf("?");
  if (query >= 0) return QUERY.exec(path.slice(query + 1))?.[1];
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
      const short = SHORT.exec(path)?.[1];
      if (short) return short;
    } else {
      const redirected = WATCH.test(fragment) && watch(fragment);
      const route = ROUTE.exec(fragment) ?? ROUTE.exec(path);
      if (redirected || route) return redirected || route?.[1];
    }
    const video = watch(path) ?? QUERY.exec(fragment.replace(/^!/, ""))?.[1];
    if (video) return video;
  }
}
