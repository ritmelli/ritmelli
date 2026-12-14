const DRAWINGS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/>',
  "mic-off": '<path d="M9 5a3 3 0 0 1 6 0v5"/><path d="M5 11a7 7 0 0 0 11.4 5.4"/><path d="M12 18v3"/><path d="M3 3l18 18"/>',
  play: '<path d="M7 4.8L19.2 12L7 19.2Z" fill="currentColor" stroke="currentColor" stroke-width="2.6" stroke-linejoin="round"/>',
  more: '<circle cx="6" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1.4" fill="currentColor" stroke="none"/><circle cx="18" cy="12" r="1.4" fill="currentColor" stroke="none"/>',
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
