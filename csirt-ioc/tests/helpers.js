import { readdirSync, readFileSync } from "node:fs";
import { Miniflare, convertV4MiniflareOptions } from "miniflare";

const root = new URL("../", import.meta.url).pathname;

/** Avvia il Worker compilato (.build) in workerd, con D1 locale e rete simulata. */
export function start(outbound, bindings = {}) {
  const build = root + ".build/";
  const files = readdirSync(build).filter((f) => f === "index.js" || f.endsWith(".txt"));
  return new Miniflare(convertV4MiniflareOptions({
    modules: files.sort((a, b) => (b === "index.js") - (a === "index.js")).map((f) => ({
      type: f === "index.js" ? "ESModule" : "Text", path: build + f, contents: readFileSync(build + f, "utf8"),
    })),
    modulesRoot: build,
    compatibilityDate: "2026-12-15",
    d1Databases: ["DB"],
    assets: {
      directory: root + "web", binding: "ASSETS",
      routerConfig: { invoke_user_worker_ahead_of_assets: true, has_user_worker: true },
    },
    bindings: { CSIRT_SOURCE: "https://csirt.test/feed", IOS_SOURCE: "https://ios.test/data", ...bindings },
    outboundService: outbound,
  }));
}
