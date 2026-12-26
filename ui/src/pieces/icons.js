const DRAWINGS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/>',
  "mic-off": '<path d="M9 5a3 3 0 0 1 6 0v5"/><path d="M5 11a7 7 0 0 0 11.4 5.4"/><path d="M12 18v3"/><path d="M3 3l18 18"/>',
  "mic-filled": '<rect x="8.5" y="2.5" width="7" height="11.5" rx="3.5" fill="currentColor" stroke="none"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0" stroke-width="2.1"/><path d="M12 17.5v3.5M9 21h6" stroke-width="2.1"/>',
  "waves-filled": '<path d="M4 10v4M8 6.5v11M12 3.5v17M16 6.5v11M20 10v4" stroke-width="2.4"/>',
  "queue-filled": '<circle cx="4.5" cy="7" r="1.4" fill="currentColor" stroke="none"/><circle cx="4.5" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="4.5" cy="17" r="1.4" fill="currentColor" stroke="none"/><path d="M9 7h11M9 12h11M9 17h8" stroke-width="2.2"/>',
  "layers-filled": '<polygon points="12 3 3 7.8 12 12.6 21 7.8 12 3" fill="currentColor" stroke="none"/><path d="M3.5 12.6 12 17.2l8.5-4.6" stroke-width="2.1"/><path d="M3.5 16.6 12 21.2l8.5-4.6" stroke-width="2.1"/>',
  music: '<path d="M9 18V6l11-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="17.5" cy="16" r="2.5"/>',
  check: '<path d="M5 12.5 9.5 17 19 7"/>',
  back: '<path d="m14 5-7 7 7 7" stroke-width="2.3"/>',
  natural: '<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8L12 3z"/>',
  "radio-set": '<rect x="4" y="8" width="16" height="11" rx="2.5"/><path d="M8 8l7-4"/><circle cx="9" cy="13.5" r="2"/><path d="M14 12h3M14 15h3"/>',
  megaphone: '<path d="M3 11v2a2 2 0 0 0 2 2h2l9 4V5L7 9H5a2 2 0 0 0-2 2z"/><path d="M7 15l1.5 5"/>',
  microphone: '<circle cx="12" cy="12" r="2"/><path d="M8.5 8.5a5 5 0 0 0 0 7M15.5 8.5a5 5 0 0 1 0 7M5.5 5.5a9.5 9.5 0 0 0 0 13M18.5 5.5a9.5 9.5 0 0 1 0 13"/>',
  spiral: '<circle cx="5" cy="12" r="1.1" fill="currentColor"/><path d="M9 8a5 5 0 0 1 0 8m3-11a9 9 0 0 1 0 14m3-16a12 12 0 0 1 0 18"/>',
  toilet: '<path d="M4 21V6a3.5 3.5 0 0 1 7 0v1M6 12a5 5 0 0 1 10 0zm2 3v1m3-1v1m3-1v1m-7 3v1m4-1v1m4-1v1" transform="translate(2 0)"/>',
  cathedral: '<path d="M12 3l3 5v13H9V8l3-5z"/><path d="M4 13l5-3v11H4v-8zM20 13l-5-3v11h5v-8z"/>',
  robot: '<rect x="4" y="7" width="16" height="13" rx="4"/><path d="M12 3v4M2 12v3m20-3v3M9 12v1m6-1v1m-5 3.5h4"/>',
  head: '<path d="M3 12h2M7 8v8M11 5v14M15 8v8M19 10v4M21 12h0"/>',
  squirrel: '<path d="M9 17c-3-2-1-6 1-8 2-4-1-7-4-6C2 4 2 9 5 9m0 0c-5 5-2 12 5 12h9c0-2-1-3-4-3 2-1 2-3 2-5h2q4 0 2-3l-2-3-1-4-3 3q-3 2-2 6-4 1-4 5M18 9h.1"/>',
  demon: '<circle cx="12" cy="13" r="6.5"/><path d="M6.5 8 5 3.5l4 3M17.5 8 19 3.5l-4 3"/><path d="M9.5 12.5h1M13.5 12.5h1M9.5 16c1.5-1 3.5-1 5 0"/>',
  alien: '<path d="M12 3.5c-4.5 0-7 3.2-7 7.2 0 4.5 3.5 9.8 7 9.8s7-5.3 7-9.8c0-4-2.5-7.2-7-7.2z"/><ellipse cx="9.2" cy="11.5" rx="1.6" ry="1.1" transform="rotate(24 9.2 11.5)"/><ellipse cx="14.8" cy="11.5" rx="1.6" ry="1.1" transform="rotate(-24 14.8 11.5)"/>',
  "blown-speaker": '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
  play: '<path d="M7 4.8L19.2 12L7 19.2Z" fill="currentColor" stroke="currentColor" stroke-width="2.6" stroke-linejoin="round"/>',
  more: '<circle cx="6" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="18" cy="12" r="1.4" fill="currentColor" stroke="none"/>',
  bookmark: '<path d="M6 4h12v17l-6-4-6 4V4z"/>',
  trash: '<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13"/>',
  "sync-ready": '<path d="M3 10v4M7.5 6v12M12 3v18M16.5 7v10M21 10v4" stroke-width="2.2"/>',
  grip: '<path d="M5 9h14M5 15h14"/>',
  copy: '<rect x="8.5" y="8.5" width="12" height="13" rx="2.7"/><path d="M5 16H4.8A2.3 2.3 0 0 1 2.5 13.7V5.2A2.7 2.7 0 0 1 5.2 2.5h6.6a2.7 2.7 0 0 1 2.7 2.7"/>',
  phone: '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M10.5 18h3"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  gamepad: '<path d="M8 5.2c-3.1-1-4.6.6-5.4 3.7C1.8 12 1 16 1.9 18.4c.5 1.3 1.9 1.4 3 .3L8 15.5h8l3.1 3.2c1.1 1.1 2.5 1 3-.3.9-2.4.1-6.4-.7-9.5-.8-3.1-2.3-4.7-5.4-3.7Z"/><path d="M4.9 9.6h3.6M6.7 7.8v3.6"/><g fill="currentColor" stroke="none"><circle cx="9.6" cy="12.8" r="1.2"/><circle cx="14.4" cy="12.8" r="1.2"/><circle cx="17.3" cy="7.8" r=".83"/><circle cx="19.1" cy="9.6" r=".83"/><circle cx="17.3" cy="11.4" r=".83"/><circle cx="15.5" cy="9.6" r=".83"/></g>',
  headphones: '<path d="M4 14a8 8 0 0 1 16 0"/><rect x="3" y="13" width="4" height="7" rx="2"/><rect x="17" y="13" width="4" height="7" rx="2"/>',
  pause: '<rect x="4.5" y="2.2" width="5.4" height="19.6" rx="2.4" fill="currentColor" stroke="none"/><rect x="14.1" y="2.2" width="5.4" height="19.6" rx="2.4" fill="currentColor" stroke="none"/>',
  previous: '<path d="M12.2 5.4L3.4 12L12.2 18.6ZM21 5.4L12.2 12L21 18.6Z" fill="currentColor" stroke-width="2.4"/>',
  next: '<path d="M3 5.4L11.8 12L3 18.6ZM11.8 5.4L20.6 12L11.8 18.6Z" fill="currentColor" stroke-width="2.4"/>',
  headset: '<path d="M4 13v-1a8 8 0 0 1 16 0v1"/><rect x="3" y="12" width="3.8" height="6.2" rx="1.9"/><rect x="17.2" y="12" width="3.8" height="6.2" rx="1.9"/><path d="M19 18v.6a3 3 0 0 1-3 3h-3.6"/>',
  "up-down": '<path d="M7 9l5-5 5 5m-10 6 5 5 5-5"/>',
  search: '<circle cx="11" cy="11" r="7.5"/><path d="m20 20-3.5-3.5"/>',
  link: '<path d="M10 13a4 4 0 0 0 6 0l3-3a4 4 0 0 0-6-6l-1.5 1.5"/><path d="M14 11a4 4 0 0 0-6 0l-3 3a4 4 0 0 0 6 6l1.5-1.5"/>',
  repeat: '<path d="M16.5 3.5l3.5 3.5-3.5 3.5M3.5 11.5v-.5a4.5 4.5 0 0 1 4.5-4.5h12M7.5 20.5L4 17l3.5-3.5M20.5 12.5v.5a4.5 4.5 0 0 1-4.5 4.5H4" stroke-width="2.1"/>',
  queue: '<path d="M4 7h16M4 12h16M4 17h10"/>',
  warning: '<path d="M10.3 4.3 2.6 17.7A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-2.8L13.7 4.3a2 2 0 0 0-3.4 0Z"/><path d="M12 9.5v4.5"/><circle cx="12" cy="17" r="0.6" fill="currentColor"/>',
  waveform: '<path d="M3 10.5v3M6 8v8M9 5.5v13M12 3v18M15 6v12M18 8.5v7M21 10.5v3"/>',
  shuffle: '<path d="M3 17h2.6c1.7 0 2.8-.7 3.8-2.1l4.2-5.8C14.6 7.7 15.7 7 17.4 7H21M3 7h2.6c1.7 0 2.8.7 3.8 2.1l.5.7M14.1 14.2l.5.7c1 1.4 2.1 2.1 3.8 2.1H21M18.5 4.5 21 7l-2.5 2.5M18.5 14.5 21 17l-2.5 2.5"/>',
  minimize: '<path d="M5 12h14"/>',
  maximize: '<rect x="5" y="5" width="14" height="14" rx="1.5"/>',
  restore: '<rect x="5" y="8" width="11" height="11" rx="1.5"/><path d="M8 5h9.5A1.5 1.5 0 0 1 19 6.5V16"/>',
  download: '<path d="M12 4v11"/><path d="m7 11 5 5 5-5"/><path d="M5 19h14"/>',
  plus: '<path d="M12 5v14M5 12h14"/>',
  bolt: '<path d="M13 3L4.5 14h6.5l-1 7L19.5 10H13l0-7z"/>',
  edit: '<path d="M12 20h9"/><path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z"/>',
  external: '<path d="M14 5h5v5"/><path d="M10 14 19 5"/><path d="M18 13v5a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h5"/>',
  trumpet: '<path d="M2.5 12h12.5l6.5-4.5v9L15 12"/><path d="M2.5 10v4"/><path d="M8.5 9.2v2.8M11 9.2v2.8M13.5 9.2v2.8"/><path d="M7.5 12v2a2.2 2.2 0 0 0 2.2 2.2h3.1a2.2 2.2 0 0 0 2.2-2.2v-2"/>',
  clap: '<path d="M10.5 4.2l-.7-2M13.5 3.6V1.6M16.4 5l1.3-1.6"/><path d="M7.2 12.2l4.4-4.6a1.4 1.4 0 0 1 2 2L11 12.3"/><path d="M10.5 13.8l4.5-4.4a1.4 1.4 0 0 1 2 2l-4.2 4.3"/><path d="M12.8 15.5l4-3.7a1.4 1.4 0 0 1 1.9 2l-4.4 4.3a5 5 0 0 1-7.1-.1l-.8-.8a5 5 0 0 1 .1-7.1l2.8-2.9a1.4 1.4 0 0 1 2 2"/>',
  smile: '<circle cx="11" cy="13" r="7.5"/><path d="M7.6 14a3.6 3.6 0 0 0 6.8 0Z"/><path d="M8.3 10.8c.5-.7 1.3-.7 1.8 0M12 10.8c.5-.7 1.3-.7 1.8 0"/><path d="M17.8 5.6l2.1-1.6M19.3 8.6l2.3-.4"/>',
  drum: '<ellipse cx="12" cy="11.5" rx="7.5" ry="2.8"/><path d="M4.5 11.5v5.6c0 1.6 3.4 2.8 7.5 2.8s7.5-1.2 7.5-2.8v-5.6"/><path d="M8.5 14v5.3M15.5 14v5.3"/><path d="M6.5 5l5.5 5.2M17.5 5L12 10.2"/>',
  bell: '<path d="M6.5 16h11l-1.4-2.4V10a4.1 4.1 0 1 0-8.2 0v3.6L6.5 16z"/><path d="M10.2 18.8a2 2 0 0 0 3.6 0"/><path d="M3.8 9.6a6.2 6.2 0 0 0 0 4.8M20.2 9.6a6.2 6.2 0 0 1 0 4.8"/>',
  trophy: '<path d="M8 4h8v5a4 4 0 0 1-8 0V4z"/><path d="M8 6H5a2 2 0 0 0 0 4h3M16 6h3a2 2 0 0 1 0 4h-3"/><path d="M12 13v5M8 20h8"/>',
  cricket: '<path d="M14.2 12.2a3 3 0 1 1 5.7-1.8c.7 2.4-1.1 4.1-3.3 4M17.8 8.5q.5-3.5 4.4-4.8M16 8.3Q15.6 5 13 3.5M3.2 15.4l4.5-4.9a5 5 0 0 1 6.8.2M14.4 14.2l3.7 4.1h2.7M3.1 15.4l-1.6 1.8M7.2 14.9l-4 .5M14.6 14.3l-3.1.4"/><path d="M9.2 18.6H6.6l2.1-6.1a1.5 1.5 0 0 1 2.5-.6l3.4 3.2-1.5 3.5h-1.3"/>',
  trombone: '<path d="M2.5 15L15 9.2l5.8-3.6v7.4L15 10.6"/><path d="M6.8 13.1l1.2 3.4L20.5 13.8a1.7 1.7 0 0 0-.6-3.3l-11.2 2.4"/><path d="M2.2 13.6l.9 2.8"/>',
  "wifi-off": '<path d="M2 8.8a15 15 0 0 1 11-3.5M18.3 6.8A15 15 0 0 1 22 8.8M5 12.6a10 10 0 0 1 7.4-2.5M16.2 11.4a10 10 0 0 1 2.8 1.2M8.5 16.4a5 5 0 0 1 7 0"/><circle cx="12" cy="19.5" r=".8" fill="currentColor"/><path d="M3 3l18 18"/>',
  keyboard: '<rect x="1.6" y="5" width="20.8" height="14" rx="3"/><path d="M5.7 9h.1M10 9h.1M14 9h.1M18.2 9h.1M5.7 12h.1M10 12h.1M14 12h.1M18.2 12h.1M8 15.2h8"/>',
};

/** @typedef {keyof typeof DRAWINGS} IconName */

/**
 * The markup of a line drawing of the icon set, by its name, with the stroke of the approved prototype in the color of
 * the text around it. Its size is the CSS of the piece or the layout that shows it.
 * @param {IconName} name
 */
export function icon(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"
stroke-linejoin="round" aria-hidden="true">${DRAWINGS[name]}</svg>`;
}

/**
 * The markup of the drawing of a name that comes from the app, such as the look of a voice effect or the icon of a
 * quick sound. A name with no drawing in the set, or no name, draws the music note, as the prototype does.
 * @param {string | null | undefined} name
 */
export function iconOf(name) {
  return icon(name && Object.hasOwn(DRAWINGS, name) ? /** @type {IconName} */ (name) : "music");
}
