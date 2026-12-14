import { mount as pairing } from "../pieces/pairing/piece.js";

/** @import { Tools } from "../main.js" */

/**
 * @param {HTMLElement} root
 * @param {Tools} tools
 */
export function mount(root, tools) {
  pairing(root.appendChild(Object.assign(document.createElement("section"), { id: "pairing" })), tools);
}
