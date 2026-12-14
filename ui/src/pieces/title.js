/** @import { PlaybackTrack, State } from "../contract.js" */
/** @typedef {{readonly title: string, readonly channel: string | null, readonly album_title: string | null, readonly album_artist: string | null}} Titled */

const TITLE_NOISE = /\s*[([](official( music)? video|official audio|audio|video ?clip|clipe oficial|lyric video|lyrics?|letra|visualizer|videoclipe|v[ií]deo oficial)[)\]]/gi;

/** @param {string} text */
const fold = (text) => text.toLowerCase().normalize("NFD").replace(/[^a-z0-9]/g, "");

/**
 * Splits a YouTube or library title into song and artist, stripping common video tags and swapping when the channel
 * matches the right side, as v0.7.0 did.
 * @param {Titled} item
 * @param {string} [untitled]
 */
export function splitTitle(item, untitled = "") {
  const channel = (item.channel ?? "").replace(/ - Topic$/, "");
  if (item.album_title) return { song: item.album_title, artist: item.album_artist || channel };
  let song = (item.title || untitled).replace(TITLE_NOISE, "").trim();
  let artist = channel;
  const cut = song.indexOf(" - ");
  if (cut > 0) {
    let left = song.slice(0, cut).trim();
    let right = song.slice(cut + 3).trim();
    const folded = fold(channel);
    if (fold(right).includes(folded) && !fold(left).includes(folded)) [left, right] = [right, left];
    song = right;
    artist = left;
  }
  return { song: song || item.title, artist };
}

/**
 * The song and the artist of the track on the deck: those of its record when it is a track of the shelf, which knows
 * the title of its album, else those split from its title.
 * @param {PlaybackTrack} track
 * @param {State["library"]} library
 */
export function splitTrack(track, library) {
  const record = library?.shelf.find((each) => `shelf:${each.id}` === track.ref);
  return splitTitle(record ?? { ...track, album_title: null, album_artist: null });
}
