/** The link of a YouTube video, as one word, with the id as its group: the same forms as LINK of video_id.py. */
const LINK =
  /^(?:[^/]*\/\/)?(?:[^/?#]*[^\w/?#-])?(?:youtu\.be(?::\d+)?\/+|(?:youtu\.be|youtube(?:(?:kids|-nocookie)?\.com|\.googleapis\.com))(?::\d+)?(?=[/?#])(?:[^#]*#!?(?=\/))?\/*(?:(?:v|e|embed|live|shorts)\/(?!videoseries|live_stream)|(?:(?:watch|movie|playlist)(?:_popup)?(?:\.php)?\/?)?(?:\?|#(?!!?\/)!?)(?:.*?[&;])??v=))([\w-]{11})/i;
const ADDRESS = /^https?:\/\/|youtu\.be\/|youtube\.com\//i;

/**
 * The id of the first YouTube video that a text links to.
 * @param {string} text
 */
export const videoIn = (text) => text.split(/\s+/).map((word) => LINK.exec(word)?.[1]).find(Boolean);

/** @param {string} text */
export const startsWithVideo = (text) => LINK.test(text.split(/\s/, 1)[0]);

/** @param {string} text */
export const holdsLink = (text) => ADDRESS.test(text) || Boolean(videoIn(text));
