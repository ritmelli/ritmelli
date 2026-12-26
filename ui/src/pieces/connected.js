/**
 * Whether two names are of the same device, in any letter case, as the app looks for a device.
 * @param {string} name
 * @param {string} other
 */
export function sameDevice(name, other) {
  return name.toLowerCase() === other.toLowerCase();
}

/**
 * Whether a device is connected: its name is in names, the inputs or the outputs of the slice of the devices. It is
 * null while nobody can tell, with both lists empty and none read yet. The phone does not see list_read, so it cannot
 * tell with no device left either. Ask it of the device in use too: the app keeps the name of one that left when no
 * microphone is there to open.
 * @param {{list_read?: boolean, inputs: readonly string[], outputs: readonly string[]}} devices
 * @param {readonly string[]} names
 * @param {string | null} name
 */
export function connected({ list_read, inputs, outputs }, names, name) {
  if (name === null) return false;
  if (!list_read && inputs.length + outputs.length === 0) return null;
  return names.some((each) => sameDevice(each, name));
}
