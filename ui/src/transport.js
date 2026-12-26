/**
 * The transport of this page: the page link when the place that serves the page marked it with one, else the app that
 * serves it. Nothing a transport imports may import this module, which waits for the transport: the page would wait for
 * itself and never open.
 */
const marked = document.querySelector("meta[name=ritmelli-link]");
export const { command, open } = await (marked ? import("./transports/remote.js") : import("./transports/local.js"));
