import { ADDRESS, ROUTES } from "./video-routes.js";

const VIDEO = /([\w-]{11})/.source;

/** Video links accepted by Request. */
export const LINK = new RegExp(
  /(?:^|\s)(?:[^\s/]*\/\/)?(?=(?:[^\s/?#]*[^\w/?#-])?(?:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#])\S*?(?:[?&; ]v=|#!?v=|youtu\.be\/|shorts\/|embed\/)/.source + VIDEO,
  "i",
);

/** The video of a pasted row, keeping the original address for playback.
 * @param {string} text
 */
export function pastedVideo(text) {
  for (const word of text.split(/\s+/)) {
    const address = ADDRESS.exec(word);
    if (!address) continue;
    const path = (address[1] ?? "").toLowerCase() + word.slice(address[0].length);
    for (const route of ROUTES) {
      const found = route.exec(path);
      if (found) return found.at(-1);
    }
  }
}
