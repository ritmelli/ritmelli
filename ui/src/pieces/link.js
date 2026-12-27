/**
 * Finds the id of the video in a YouTube link, as its first group. The link of another site gives none, and /v/, /e/ and
 * /live/ count only right after the site.
 */
export const LINK =
  /(?:^|\s)(?:[^\s/]*\/\/)?(?=(?:[^\s/?#]*[^\w/?#-])?(?:youtube(?:(?:kids|-nocookie)?\.com|\.googleapis\.com)|youtu\.be)(?::\d+)?[/?#])(?:[^\s/?#]*\.com(?::\d+)?\/(?:v|e|live)\/(?!videoseries|live_stream)|\S*?(?:v=|youtu\.be\/|(?:shorts|embed)\/(?!videoseries|live_stream)))([A-Za-z0-9_-]{11})/i;
