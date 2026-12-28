import { ADDRESS, ROUTES } from "./video-routes.js";

/** Finds the id of the video in a YouTube link, as its first group. The link of another site gives none. */
export const LINK =
  /(?:^|\s)(?:[^\s/]*\/\/)?(?=(?:[^\s/?#]*[^\w/?#-])?(?:youtube(?:kids|-nocookie)?\.com|youtu\.be)(?::\d+)?[/?#])\S*?(?:[?&; ]v=|#!?v=|youtu\.be\/|shorts\/|embed\/)([A-Za-z0-9_-]{11})/i;

/** @param {string} text */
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
