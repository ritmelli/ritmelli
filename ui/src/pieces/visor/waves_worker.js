/**
 * The shared worker of waves.js: it gives the tabs of the browser their turns to ask the app for a waveform. A browser
 * opens at most six connections to one address, and each tab holds one for its events. With one more in each for a
 * waveform, three tabs would leave none for a press on Pause while the app reads a long record.
 * - A tab sends {ref, wanted: true}, and {ref, wanted: false} when it no longer wants it. No tab asks for a waveform
 *   that none of them wants when its turn comes.
 * - The tab that gets {ref} asks the app and sends back {ref, reply}. Each tab that wants ref by then gets the reply, a
 *   refusal too: a record that took too long for one tab is not read again for the next. With no reply from the app, or
 *   when the tab no longer wants it, reply is null, and the next tab that wants it asks.
 * - A tab holds a lock of its own for as long as it lives, and sends its name as {lock} before anything else, or a tab
 *   closed as it opens would keep its turn for good. When the tab closes or crashes, the worker gets the lock, and the
 *   next tab has its turn. The worker does the same for the tabs: it runs in the process of one of them, and a crash
 *   there ends it too.
 *
 * After an update of the app, a tab can still reach the worker of the version before, which another tab holds. So a
 * change of these messages goes in a file with another name.
 */

/** @type {Map<string, Set<MessagePort>>} */
const tabsOf = new Map();
/** @type {MessagePort | null} */
let asker = null;
const alive = crypto.randomUUID();
const held = new Promise((done) => {
  navigator.locks.request(alive, () => {
    done(null);
    return new Promise(() => {});
  });
});

function next() {
  for (const [ref, [tab]] of tabsOf) {
    if (asker) return;
    if (tab) tab.postMessage({ ref });
    else tabsOf.delete(ref);
    asker = tab ?? null;
  }
}

/** @param {MessagePort} tab */
function left(tab) {
  for (const tabs of tabsOf.values()) tabs.delete(tab);
  if (asker === tab) asker = null;
  next();
}

addEventListener("connect", (event) => {
  const [tab] = /** @type {MessageEvent} */ (event).ports;
  tab.onmessage = ({ data: { lock, ref, wanted, reply } }) => {
    if (lock) return navigator.locks.request(lock, () => left(tab));
    const tabs = tabsOf.get(ref) ?? new Set();
    if (wanted) tabsOf.set(ref, tabs.add(tab));
    else tabs.delete(tab);
    if (wanted === undefined) asker = null;
    if (reply) {
      for (const each of tabs) each.postMessage({ ref, reply });
      tabsOf.delete(ref);
    }
    next();
  };
  held.then(() => tab.postMessage({ lock: alive }));
});
