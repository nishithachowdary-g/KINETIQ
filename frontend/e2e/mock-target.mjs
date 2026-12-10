import http from "node:http";

const PORT = Number(process.env.MOCK_TARGET_PORT || 8099);
let counter = 0;

const server = http.createServer((req, res) => {
  const url = req.url || "/";

  if (url === "/health") {
    res.writeHead(200, { "Content-Type": "application/json" });
    res.end(JSON.stringify({ status: "ok" }));
    return;
  }

  if (url === "/slow") {
    setTimeout(() => {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ status: "ok", mode: "slow" }));
    }, 60);
    return;
  }

  if (url === "/mixed") {
    counter += 1;
    if (counter % 5 === 0) {
      res.writeHead(500, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ error: "simulated_upstream_500" }));
      return;
    }
    setTimeout(() => {
      res.writeHead(200, { "Content-Type": "application/json" });
      res.end(JSON.stringify({ status: "ok", seq: counter }));
    }, 15);
    return;
  }

  res.writeHead(200, { "Content-Type": "application/json" });
  res.end(JSON.stringify({ status: "ok", path: url }));
});

server.keepAliveTimeout = 200;

server.listen(PORT, "127.0.0.1", () => {
  console.log(`KINETIQ mock target listening on http://127.0.0.1:${PORT}`);
});

const shutdown = () => {
  server.closeAllConnections?.();
  server.close(() => process.exit(0));
  setTimeout(() => process.exit(0), 250).unref();
};
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
