/** Finds the id of the video in a YouTube link, as its first group. It does not check that the text is such a link. */
export const LINK = /(?:v=|youtu\.be\/|shorts\/|embed\/)([A-Za-z0-9_-]{11})/;
