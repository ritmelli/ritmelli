/** @import { Tools } from "../main.js" */

/**
 * Whether the music reaches the microphone, as the light beside its name says it: "off" with no microphone open, "warn"
 * while no filter reads the music of the open one, "ok" while one does, and nothing while no meter tells.
 * @param {Tools["mirror"]} mirror
 */
export function micReach({ state, meter }) {
  if (!state.devices?.active_mic) return "off";
  if (!meter) return "";
  return meter.readers ? "ok" : "warn";
}
