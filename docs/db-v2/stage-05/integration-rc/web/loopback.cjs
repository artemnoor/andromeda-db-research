// Outbound guard scoped exclusively to the disposable legacy frontend build and preview.
const net = require("node:net");
const fs = require("node:fs");
const realConnect = net.Socket.prototype.connect;
const api = new URL(process.env.SEO_API_ORIGIN);
if (api.origin !== process.env.API_PROXY_TARGET || api.hostname !== "127.0.0.1")
  throw Error("local API required");
net.Socket.prototype.connect = function (...args) {
  const first = args[0];
  const arg = Array.isArray(first) ? first[0] : first;
  const port = arg?.port ?? (typeof arg === "number" ? arg : undefined);
  const host =
    arg?.host ??
    arg?.hostname ??
    (typeof args[1] === "string" ? args[1] : undefined);
  if (
    port !== undefined &&
    (host !== "127.0.0.1" || String(port) !== api.port)
  ) {
    fs.appendFileSync(process.env.LOOPBACK_BLOCKED, "blocked\n");
    throw Error("Non-local-API connection refused by lab policy");
  }
  return Reflect.apply(realConnect, this, args);
};
