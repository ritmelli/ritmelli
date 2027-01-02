/**
 * The transport of this page: the page link when the place that serves the page marked it with one, else the app that
 * serves it. No transport may import this module, by any way: each would wait for the other, and the page never opens.
 */
const marked = document.querySelector("meta[name=ritmelli-link]");
const transport = marked ? import("./transports/remote.js") : import("./transports/local.js");
export const { answers, command, open } = await transport;
