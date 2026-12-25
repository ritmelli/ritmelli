/**
 * A time of the app as the language of the page writes it, with the day, the month, the hour and the minute, in the
 * time zone of the device that shows the page.
 * @param {string} iso
 */
export function when(iso) {
  const lang = document.documentElement.lang;
  return new Date(iso).toLocaleString(lang, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" });
}
