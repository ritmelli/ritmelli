document.head.append(
  Object.assign(document.createElement("link"), { rel: "stylesheet", href: new URL("switch.css", import.meta.url).href }),
);

/**
 * The on and off switch of a setting, at the size of the system switch, which switch.css draws: its pin slides to the
 * right while the switch turns blue, as long as aria-checked is "true". The piece sets aria-checked on each draw, sends
 * its command on a click and writes the name the person reads next to it; `label` names the switch for a screen reader.
 * @param {string} label
 */
export function switchButton(label) {
  const made = Object.assign(document.createElement("button"), { type: "button", className: "switch" });
  made.setAttribute("role", "switch");
  made.setAttribute("aria-label", label);
  return made;
}
