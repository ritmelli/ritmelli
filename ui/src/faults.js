/**
 * Tells the app of each error that nothing on the page caught, and of a page that never gets ready. It is a classic
 * script that runs before any sheet or module, so it hears one that does not load, and it needs no other file.
 *
 * It sends the type of the error and the lines of its stack that are in files of the page, and the same of its causes.
 * It never sends the message, which can hold the name of a song, nor the address of an image, which holds the id of a
 * video. An error with a place, but none in our files, is of an extension of the browser, and is left out. So is what
 * fails because the page leaves, which it does with each file still on its way; an iPhone still tells those when the
 * page takes more than LEAVING_MS to go. A page that stays, as when the person stops a reload, hears errors again after
 * LEAVING_MS, and one that comes back whole with Back or Forward hears them at once. A page with a page link tells
 * nothing: no app is at its address to hear it.
 */
if (!document.querySelector("meta[name=ritmelli-link]")) {
  const SRC = new URL("src/", location.href).href;
  const PLACE = /:\d+:\d+\)?$/;
  const LINE = /:[1-9]\d*:\d+\)?$/;
  const MOST = 20;
  const CHAIN = 4;
  const READY_MS = 15000;
  const LEAVING_MS = 2000;
  /** Chromium puts the type and the message on top of the stack; Firefox and Safari give only its lines. */
  const HEADED = String(new Error().stack).startsWith("Error");
  /** @typedef {{type: string, stack: string[]}} Link */
  /** @type {Set<string>} */
  const told = new Set();
  let leftAt = -LEAVING_MS;
  let readyTimer = 0;

  /**
   * Once for each place that fails, and up to MOST places. It is no command, so it gets in with the kernel stuck too.
   * Firefox and Safari fail the files as a reload starts, and Safari on an iPhone has no beforeunload to know it by. So
   * what a file that stops can cause waits for LEAVING_MS, and a page that leaves in that time never sends it. Nor does
   * one where Chromium fails the texts only as the new page takes its place, which can be long after. A SyntaxError
   * does not wait: it takes a file that came whole, and Chromium gives it no line.
   * @param {string} how
   * @param {Link[]} chain
   */
  const tell = (how, chain) => {
    const [{ type, stack }] = chain;
    const place = [type, stack[0]].join(" ");
    if (performance.now() - leftAt < LEAVING_MS || told.has(place) || told.size >= MOST) return;
    told.add(place);
    const lineless = how === "rejection" && !stack.some((line) => LINE.test(line));
    const stopped = type === "LoadError" || (lineless && type !== "SyntaxError");
    setTimeout(() => navigator.sendBeacon("/api/fault", JSON.stringify({ how, chain })), stopped ? LEAVING_MS : 0);
  };

  /**
   * The lines of the stack without the message, since a line of the message can read as one of them. The stack holds the
   * message the error was made with. When it got another one later, lines of the old one can stay: if one of them does
   * not start as a line of a stack, no line goes.
   * @param {Error} error
   */
  const linesOf = ({ message, stack }) => {
    if (!HEADED) return String(stack).split("\n");
    const [, ...lines] = String(stack).replace(message, "").split("\n");
    return lines.every((line) => line.startsWith("    at ")) ? lines : [];
  };

  /**
   * @param {string} how
   * @param {Error} error
   * @param {string} place where the browser says it broke, for an error with no stack; empty when it does not say
   */
  const tellError = (how, error, place) => {
    /** @type {Link[]} */
    const chain = [];
    for (let each = /** @type {unknown} */ (error); each instanceof Error && chain.length < CHAIN; each = each.cause) {
      const first = !chain.length;
      const lines = linesOf(each).filter((line) => PLACE.test(line));
      if (first && place && !lines.length) lines.push(place);
      const stack = lines.filter((line) => line.includes(SRC));
      if (first && lines.length && !stack.length) return;
      chain.push({ type: each.name, stack });
    }
    tell(how, chain);
  };

  /**
   * The place of an error of a module that did not load: its address, which only the message has, or the fields that
   * Firefox and Safari give a syntax error. Chromium names no place for that one.
   * @param {any} error
   */
  const named = ({ message, fileName, lineNumber, sourceURL, line }) => {
    const file = message.split(SRC)[1]?.match(/^\S+/)?.[0];
    if (file) return `@${SRC}${file}:0:0`;
    return fileName || sourceURL ? `@${fileName || sourceURL}:${lineNumber ?? line}:0` : "";
  };

  addEventListener("error", ({ target, error, filename, lineno, colno }) => {
    if (error instanceof Error) tellError("error", error, `@${filename}:${lineno}:${colno}`);
    const address = target instanceof HTMLScriptElement ? target.src : target instanceof HTMLLinkElement ? target.href : "";
    if (address.startsWith(SRC)) tell("load", [{ type: "LoadError", stack: [`@${address}:0:0`] }]);
  }, true);
  addEventListener("unhandledrejection", ({ reason }) => {
    if (reason instanceof Error) tellError("rejection", reason, named(reason));
  });
  addEventListener("beforeunload", () => {
    leftAt = performance.now();
  });
  addEventListener("pageshow", ({ persisted }) => {
    if (persisted) leftAt = -LEAVING_MS;
  });

  /**
   * A page out of sight can wait for long with nothing wrong, so only the time in sight counts. A page that seems to
   * leave as the time ends tells nothing, so it is looked at again after LEAVING_MS, in case it stayed.
   * @param {number} ms
   */
  const awaitReady = (ms) => {
    const ready = () => document.querySelector("body[data-ready]");
    clearTimeout(readyTimer);
    if (document.hidden || ready()) return;
    readyTimer = setTimeout(() => {
      if (ready() || told.size) return;
      tell("ready", [{ type: "NotReady", stack: [] }]);
      if (!told.size) awaitReady(LEAVING_MS);
    }, ms);
  };
  document.addEventListener("visibilitychange", () => awaitReady(READY_MS));
  awaitReady(READY_MS);
}
