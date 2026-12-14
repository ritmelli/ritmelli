const DRAWINGS = {
  mic: '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0"/><path d="M12 18v3"/>',
  "mic-off": '<path d="M9 5a3 3 0 0 1 6 0v5"/><path d="M5 11a7 7 0 0 0 11.4 5.4"/><path d="M12 18v3"/><path d="M3 3l18 18"/>',
  copy: '<rect x="8.5" y="8.5" width="12" height="13" rx="2.7"/><path d="M5 16H4.8A2.3 2.3 0 0 1 2.5 13.7V5.2A2.7 2.7 0 0 1 5.2 2.5h6.6a2.7 2.7 0 0 1 2.7 2.7"/>',
  phone: '<rect x="6" y="2.5" width="12" height="19" rx="2.5"/><path d="M10.5 18h3"/>',
  x: '<path d="M6 6l12 12M18 6 6 18"/>',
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
