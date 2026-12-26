/**
 * The save button of a YouTube video, for any piece: the ⊕ saves it to the shelf, a ring fills while it downloads, the ✓
 * says it is on the shelf, and the ⊕ comes back when its download failed.
 * The video is the resolved video of the track, or its ref without "youtube:": an id, or a pasted link. A link the
 * download brought to the shelf is found by the record_id of its download.
 * The piece places the button and paints it again on each change of the mirror. A click on the ⊕ sends save, and a click
 * on the ✓ sends delete, with Undo in the notice, but in the queue, whose ✓ takes no press. A click while it downloads
 * says that it is already downloading.
 * Undo sends save too, so the video downloads again. Once it is on the shelf, also after a failed download and a Retry,
 * an edit gives its record what the removed one had and it lacks: the place in Quick sounds, the icon, the short title
 * and the title. The app looks up the album track of a new record by its title, so the title of a record that had an
 * album waits for that lookup, and then goes in an edit of its own: before it, the cover and the artist of the album
 * would not come. What the person changes in the new record during that wait stays, also when the button removes it
 * again and Undo brings it back. A record with an album that still had the title of its video gets no title: the edit
 * would put it in the place of the album title. With no Undo, the ⊕ saves a new record.
 * The hero and the queue show the button off the shelf. On the shelf, the queue shows it for a similar entry,
 * the hero for a track the deck plays from YouTube, and all for a video the page showed off it. The page
 * keeps one memory of the videos it showed off the shelf, filled by all.
 * A piece can give the button looks of its own in place of these icons, as the search on the desk and the queue do: a
 * .get to save, a .gauge that holds the ring of the download, and a .kept for a video on the shelf, one over the other,
 * the sheet of the button showing the one of the look.
 */

import { notice, noticeDone, told } from "../../notice.js";

/** @import { Commands, LibraryRecord, State } from "../../contract.js" */
/** @import { Tools } from "../../main.js" */

const SAVE = `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round"
stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="8.6"/><path d="M12 8v8M8 12h8"/></svg>`;
const ICONS = {
  save: SAVE,
  retry: SAVE,
  downloading: '<span class="ring" aria-hidden="true"></span>',
  saved: `<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="9.6" fill="currentColor"/>
<path d="M7.8 12.3l2.8 2.8 5.6-5.8" fill="none" stroke="#2A1812" stroke-width="2.2" stroke-linecap="round"/></svg>`,
};
const LOOK_RANK = { save: 0, retry: 1, downloading: 2, saved: 3 };

/** @type {Set<string>} */
const offShelf = new Set();
/** @type {Map<string, string>} */
const onDeck = new Map();
/**
 * The removed records that Undo brings back, by the video of the click, each until giveBack has nothing more to send
 * for it or the button removes the video again. rev is the revision of the delete: a mirror behind it still shows the
 * removed record. came is the new record as the page first saw it: from then on only the title is left to give.
 * @type {Map<string, {kept: LibraryRecord, came?: LibraryRecord, rev: number, send: Tools["send"],
 *   mirror: Tools["mirror"]}>}
 */
const undone = new Map();

document.head.append(
  Object.assign(document.createElement("link"), { rel: "stylesheet", href: new URL("button.css", import.meta.url).href }),
);

/** @param {string} ref */
export function videoOf(ref) {
  return ref.startsWith("youtube:") ? ref.slice("youtube:".length) : "";
}

/**
 * The video of a track, also of a record of the shelf: for a shelf ref, the video of the download that brought it else
 * its youtube_id; for a YouTube ref with a resolved video, the one whose save state ranks higher (saved > downloading >
 * retry > save), breaking ties toward the resolved video.
 * @param {State} state
 * @param {string} ref
 * @param {string | null} [video]
 */
export function videoOn(state, ref, video) {
  const fetched = state.library?.downloads.find((each) => `shelf:${each.record_id}` === ref);
  const record = state.library?.shelf.find((each) => `shelf:${each.id}` === ref);
  const fromRef = videoOf(fetched ? fetched.id : ref) || (record?.youtube_id ?? "");
  if (!video || !videoOf(ref)) return fromRef;
  return LOOK_RANK[saveLook(state, video).look] >= LOOK_RANK[saveLook(state, fromRef).look] ? video : fromRef;
}

/**
 * @param {string} video
 * @param {string} title
 */
export function saveButton(video, title) {
  const button = Object.assign(document.createElement("button"), { type: "button", className: "save" });
  Object.assign(button.dataset, { video, title });
  return button;
}

/** @param {HTMLButtonElement} button */
function saveArgs(button) {
  const { video, title } = button.dataset;
  return video?.includes("://") ? { url: video, title } : { youtube_id: video, title };
}

/**
 * @param {State} state
 * @param {string | undefined} video
 * @returns {{look: keyof typeof ICONS, percent: number, kept: LibraryRecord | undefined}}
 */
export function saveLook(state, video) {
  const download = state.library?.downloads.find((each) => each.id === `youtube:${video}`);
  const kept = state.library?.shelf.find((record) => record.youtube_id === video || record.id === download?.record_id);
  const look = kept ? "saved" : download?.status === "running" ? "downloading" : download?.status === "error" ? "retry" : "save";
  return { look, percent: look === "downloading" ? Math.round((download?.progress ?? 0) * 100) : 0, kept };
}

/**
 * @param {State} state
 * @param {string} video
 * @param {boolean} alwaysShown
 */
export function showsSave(state, video, alwaysShown) {
  if (!video) return false;
  for (const each of state.library?.downloads ?? []) {
    if (each.record_id && offShelf.has(videoOf(each.id))) offShelf.add(each.record_id);
  }
  if (saveLook(state, video).look !== "saved") offShelf.add(video);
  return alwaysShown || offShelf.has(video);
}

/**
 * The button of the track on the deck, for the hero: its video, once found for the ref of the track, is
 * kept for that ref, for when the state stops naming it, and it shows and paints as the top of this file says.
 * @param {HTMLButtonElement} button
 * @param {State} state
 * @param {Tools["t"]} t
 */
export function paintTrackSave(button, state, t) {
  const track = state.playback?.track;
  const ref = track?.ref ?? "", onTrack = track?.video ?? "";
  const found = videoOn(state, ref, onTrack);
  if (found) onDeck.set(ref, found);
  const video = onDeck.get(ref) ?? onTrack;
  Object.assign(button.dataset, { video, title: track?.title ?? "" });
  const trackShown = showsSave(state, onTrack, false);
  button.hidden = !(showsSave(state, video, Boolean(videoOf(ref))) || trackShown);
  if (!button.hidden) paintSave(button, state, t);
}

/**
 * @param {string} text
 * @returns {string[]}
 */
const wordsOf = (text) => text.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "").match(/[\p{L}\p{N}_]+/gu) ?? [];

/**
 * Whether a record with an album still has the title of its video. That title shares a word with the one of the album
 * track, or the app would not have matched them. A new name takes the place of both titles, and in older versions only
 * of the first: an older name that shares a word with the album title counts as the title of the video.
 * @param {LibraryRecord} record
 */
function titledByVideo({ title, album_title }) {
  if (!album_title || title === album_title) return false;
  const named = wordsOf(title);
  return wordsOf(album_title).some((word) => named.includes(word));
}

/**
 * Sends the edits of each Undo whose video is on the shelf again: one as soon as the page sees the new record, and one
 * for a title that waits for the lookup. That wait ends with no edit when the title is not the one the record came
 * with, or when the record is a later one of the same video, which has another added. One function serves them all: the
 * mirror keeps a listener once, however many times it subscribes, and never lets it go.
 */
function giveBack() {
  for (const [video, owed] of undone) {
    const { kept, came, rev, send, mirror } = owed;
    const back = mirror.rev < rev ? undefined : saveLook(mirror.state, video).kept;
    if (!back) continue;
    if (came && (back.added !== came.added || back.title !== came.title)) {
      undone.delete(video);
      continue;
    }
    /** @type {Commands["edit"]["args"]} */
    const args = { id: back.id };
    if (!came) {
      owed.came = back;
      if (kept.quick && !back.quick) args.quick = true;
      if (kept.icon && !back.icon) args.icon = kept.icon;
      if (kept.short_title && !back.short_title) args.short_title = kept.short_title;
    }
    const renamed = kept.title !== back.title && !titledByVideo(kept);
    if (!renamed || !kept.album_title || back.cover_looked_up) {
      undone.delete(video);
      if (renamed) args.title = kept.title;
    }
    if (Object.keys(args).length > 1) told(send("edit", args));
  }
}

/**
 * @param {HTMLButtonElement} button
 * @param {Tools} tools
 */
export function pressSave(button, { send, mirror, t }) {
  const args = saveArgs(button);
  const { video = "" } = button.dataset;
  const keep = () =>
    send("save", args).then((reply) => (reply.ok ? noticeDone(t("save.started")) : notice(reply.error)));
  const { look, kept } = saveLook(mirror.state, video);
  if (look === "downloading") {
    noticeDone(t("save.already_downloading"));
    return;
  }
  if (!kept) {
    keep();
    return;
  }
  const owed = undone.get(video)?.kept;
  const removed = owed ? { ...kept, title: owed.title, album_title: owed.album_title } : kept;
  send("delete", { id: kept.id }).then((reply) => {
    const undo = async () => {
      await keep();
      undone.set(video, { kept: removed, rev: reply.rev, send, mirror });
      mirror.subscribe(giveBack);
      giveBack();
    };
    if (!reply.ok) {
      notice(reply.error);
      return;
    }
    undone.delete(video);
    noticeDone(t("save.removed"), { label: t("save.undo"), run: undo });
  });
}

/**
 * @param {HTMLButtonElement} button
 * @param {State} state
 * @param {Tools["t"]} t
 * @param {string} [looks] the markup of every look, in place of its icon
 */
export function paintSave(button, state, t, looks = "") {
  const { video, title = "", drawn = "" } = button.dataset;
  const { look, percent } = saveLook(state, video);
  if (drawn === `${look} ${percent} ${title}`) return;
  if (!drawn.startsWith(`${look} `)) {
    button.className = `save ${look}`;
    if (!looks || !drawn) button.innerHTML = looks || ICONS[look];
  }
  button.dataset.drawn = `${look} ${percent} ${title}`;
  button.style.setProperty("--p", `${percent}%`);
  button.setAttribute("aria-label", t(`save.button.${look}`, { title, percent }));
}
