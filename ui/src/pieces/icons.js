const DRAWINGS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/>',
  "mic-off": '<path d="M9 5a3 3 0 0 1 6 0v5"/><path d="M5 11a7 7 0 0 0 11.4 5.4"/><path d="M12 18v3"/><path d="M3 3l18 18"/>',
  "mic-filled": '<rect x="8.5" y="2.5" width="7" height="11.5" rx="3.5" fill="currentColor" stroke="none"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0" stroke-width="2.1"/><path d="M12 17.5v3.5M9 21h6" stroke-width="2.1"/>',
  "waves-filled": '<path d="M4 10v4M8 6.5v11M12 3.5v17M16 6.5v11M20 10v4" stroke-width="2.4"/>',
  "queue-filled": '<circle cx="4.5" cy="7" r="1.4" fill="currentColor" stroke="none"/><circle cx="4.5" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="4.5" cy="17" r="1.4" fill="currentColor" stroke="none"/><path d="M9 7h11M9 12h11M9 17h8" stroke-width="2.2"/>',
  "layers-filled": '<polygon points="12 3 3 7.8 12 12.6 21 7.8 12 3" fill="currentColor" stroke="none"/><path d="M3.5 12.6 12 17.2l8.5-4.6" stroke-width="2.1"/><path d="M3.5 16.6 12 21.2l8.5-4.6" stroke-width="2.1"/>',
  play: '<path d="M7 4.8L19.2 12L7 19.2Z" fill="currentColor" stroke="currentColor" stroke-width="2.6" stroke-linejoin="round"/>',
  more: '<circle cx="6" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="18" cy="12" r="1.4" fill="currentColor" stroke="none"/>',
  copy: '<rect x="8.5" y="8.5" width="12" height="13" rx="2.7"/><path d="M5 16H4.8A2.3 2.3 0 0 1 2.5 13.7V5.2A2.7 2.7 0 0 1 5.2 2.5h6.6a2.7 2.7 0 0 1 2.7 2.7"/>',
  phone: '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M10.5 18h3"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
  gamepad: '<path d="M8 5.2c-3.1-1-4.6.6-5.4 3.7C1.8 12 1 16 1.9 18.4c.5 1.3 1.9 1.4 3 .3L8 15.5h8l3.1 3.2c1.1 1.1 2.5 1 3-.3.9-2.4.1-6.4-.7-9.5-.8-3.1-2.3-4.7-5.4-3.7Z"/><path d="M4.9 9.6h3.6M6.7 7.8v3.6"/><g fill="currentColor" stroke="none"><circle cx="9.6" cy="12.8" r="1.2"/><circle cx="14.4" cy="12.8" r="1.2"/><circle cx="17.3" cy="7.8" r=".83"/><circle cx="19.1" cy="9.6" r=".83"/><circle cx="17.3" cy="11.4" r=".83"/><circle cx="15.5" cy="9.6" r=".83"/></g>',
  headphones: '<path d="M4 14a8 8 0 0 1 16 0"/><rect x="3" y="13" width="4" height="7" rx="2"/><rect x="17" y="13" width="4" height="7" rx="2"/>',
  search: '<circle cx="11" cy="11" r="7.5"/><path d="m20 20-3.5-3.5"/>',
};

/**
 * The markup of a line drawing of the icon set, by its name, with the stroke of the approved prototype in the color of
 * the text around it. Its size is the CSS of the piece or the layout that shows it.
 * @param {keyof typeof DRAWINGS} name
 */
export function icon(name) {
  return `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round"
stroke-linejoin="round" aria-hidden="true">${DRAWINGS[name]}</svg>`;
}
