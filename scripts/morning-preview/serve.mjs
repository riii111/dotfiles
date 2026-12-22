import { createServer } from "node:http";
import { randomBytes } from "node:crypto";
import { readFileSync } from "node:fs";
const html = readFileSync(new URL("./dist/index.html", import.meta.url));
const path = "/" + randomBytes(24).toString("hex") + "/";
const server = createServer((req, res) => {
  if (req.headers.host !== host || req.url !== path || req.method !== "GET") {
    res.writeHead(404).end();
    return;
  }
  res
    .writeHead(200, {
      "Content-Type": "text/html; charset=utf-8",
      "Cache-Control": "no-store",
      "Referrer-Policy": "no-referrer",
      "Content-Security-Policy":
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    })
    .end(html);
});
let host;
server.listen(0, "127.0.0.1", () => {
  host = "127.0.0.1:" + server.address().port;
  console.log("http://" + host + path);
});
