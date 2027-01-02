/** @type {HTMLMetaElement | null} */
const mark = document.querySelector("meta[name=ritmelli-pictures]");
const pairs = mark?.content.split(" ").map((pair) => pair.split(/=(.*)/));

/**
 * The address this page loads a picture from, given the address of the picture. A page served from another place may be
 * let load only from there. The mark ritmelli-pictures, which tools/page.py writes, then tells it where its pictures
 * are: pairs FROM=TO with a space between them. The first FROM that starts the address gives way to its TO. An address
 * that no FROM starts gives an empty one, which an image fails on with no request. Without the mark, each picture loads
 * from its own address.
 * @param {string} address
 */
export function pictured(address) {
  if (!pairs) return address;
  const [from, to] = pairs.find(([start]) => address.startsWith(start)) ?? [address, ""];
  return to + address.slice(from.length);
}
