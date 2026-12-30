const LOAD = performance.timeOrigin;
/** @type {Array<{key: string, close: () => void}>} */
const stack = [];
/** The depth of the entry that history is at, and whether a step of settle is on its way to another. */
let depth = 0;
let going = false;
/** @type {() => boolean} */
let held = () => false;

/**
 * Gives history one entry per overlay of the stack. While a step is on its way it waits, and the landing settles again:
 * an entry added meanwhile would be the one the step leaves.
 */
function settle() {
  if (going) return;
  while (depth < stack.length) history.pushState({ load: LOAD, depth: (depth += 1) }, "");
  going = depth > stack.length;
  if (going) history.go(stack.length - depth);
}

history.replaceState({ load: LOAD }, "");
addEventListener("popstate", (event) => {
  const foreign = Boolean(event.state && event.state.load !== LOAD);
  depth = foreign ? 0 : (event.state?.depth ?? 0);
  if (going || depth > stack.length) {
    going = false;
    settle();
    return;
  }
  if (held()) {
    if (foreign || depth < stack.length) history.forward();
    return;
  }
  for (const layer of stack.splice(depth).reverse()) layer.close();
  if (foreign) history.back();
});

/**
 * Holds a history entry while an overlay stays open, so the browser or Android back button closes it before leaving
 * the page, as v0.7.0 did for search results under 900 px and the phone stage.
 * @param {string} key
 * @param {() => void} close
 */
export function pushBack(key, close) {
  if (stack.some((each) => each.key === key)) return;
  stack.push({ key, close });
  settle();
}

/**
 * Takes back the entry of an overlay that closed by itself, also under another one. The entries taken before the step
 * back runs leave history in that one step, and an overlay that opens before it runs takes the entry over.
 * @param {string} key
 */
export function popBack(key) {
  const at = stack.findIndex((each) => each.key === key);
  if (at < 0) return;
  stack.splice(at, 1);
  queueMicrotask(settle);
}

/**
 * While `hold` gives true, a back navigation closes no overlay: the history goes forward again to the entry of the top
 * one. The off card holds it, since nothing under the card may close before the app comes back.
 * @param {() => boolean} hold
 */
export function holdBack(hold) {
  held = hold;
}
