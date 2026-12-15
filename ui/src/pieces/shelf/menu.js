/**
 * Asks the shelf to open the menu of a record under a control of another piece, such as the ⋯ of a quick sound or of a
 * result of the search, from the click on that control: the shelf makes the control target the menu, and the click
 * would then close it again.
 * @param {MouseEvent} click
 * @param {HTMLElement} control
 * @param {string} id
 */
export function askRecordMenu(click, control, id) {
  click.preventDefault();
  control.dispatchEvent(new CustomEvent("ritmelli:record-menu", { bubbles: true, detail: { id } }));
}
