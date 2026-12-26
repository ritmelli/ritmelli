import { mount as offline } from "../pieces/offline/piece.js";

/** @import { Tools } from "../main.js" */

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  offline(root.appendChild(Object.assign(document.createElement("section"), { id: "offline" })), tools);
}
