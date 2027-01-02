/** One word that is the link of a YouTube video, with the id as its first group: the same as LINK of video_id.py. */
const LINK =
  /^(?:[^/]*\/\/)?(?:[^/?#]*[^\w/?#-])?(?=(?:youtube(?:kids|-nocookie|\.googleapis)?\.com|youtu\.be)(?::\d+)?[/?#])(?!.*\/(?:videoseries|live_stream))(?:[^/]+\/(?:v|e|live)\/|.*?(?:(?:\b|%[\da-f]+)v=|youtu\.be\/|shorts\/|embed\/))([\w-]{11})/i;

/**
 * The id of the first YouTube video that a text links to. The link of another site gives none.
 * @param {string} text
 */
export const videoIn = (text) => text.split(/\s+/).map((word) => LINK.exec(word)?.[1]).find(Boolean);
