import { connected } from "./connected.js";

/** @import { Tools } from "../main.js" */

/**
 * Whether the music reaches the microphone, as the light beside its name says it: "off" with no microphone open, or once
 * the open one is unplugged, "warn" while no filter reads the music of the open one, "ok" while one does, and nothing
 * while no meter tells.
 * @param {Tools["mirror"]} mirror
 */
export function micReach({ state, meter }) {
  const { devices } = state;
  if (!devices || connected(devices, devices.inputs, devices.active_mic) === false) return "off";
  if (!meter) return "";
  return meter.readers ? "ok" : "warn";
}
