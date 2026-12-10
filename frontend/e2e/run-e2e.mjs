import { spawn, execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";

const frontendDir = process.cwd();
const backendDir = path.resolve(frontendDir, "..", "backend");
const pythonBin =
  process.platform === "win32"
    ? path.resolve(backendDir, ".venv", "Scripts", "python.exe")
    : "python3";
const viteBin = path.resolve(frontendDir, "node_modules", "vite", "bin", "vite.js");
const playwrightBin = path.resolve(frontendDir, "node_modules", "@playwright", "test", "cli.js");
const e2eDbPath = path.resolve(backendDir, "e2e_kinetiq.db");

const children = [];

function killTree(child) {
  if (!child || child.pid == null) return;
  try {
    if (process.platform === "win32") {
      execFileSync("taskkill", ["/PID", String(child.pid), "/T", "/F"], { stdio: "ignore" });
    } else {
      child.kill("SIGTERM");
    }
  } catch {
    // process already exited
  }
}

async function waitForUrl(url, timeoutMs = 30_000) {
  const deadline = Date.now() + timeoutMs;
  while (Date.now() < deadline) {
    try {
      const res = await fetch(url);
      if (res.ok) return;
    } catch {
      // retry
    }
    await new Promise((r) => setTimeout(r, 300));
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function main() {
  if (fs.existsSync(e2eDbPath)) {
    fs.rmSync(e2eDbPath, { force: true });
  }

  const mockTarget = spawn(process.execPath, [path.resolve(frontendDir, "e2e", "mock-target.mjs")], {
    cwd: frontendDir,
    stdio: "inherit",
  });
  children.push(mockTarget);

  const backend = spawn(
    pythonBin,
    ["-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000"],
    {
      cwd: backendDir,
      stdio: "inherit",
      env: {
        ...process.env,
        ALLOW_PRIVATE_TARGETS: "true",
        DATABASE_URL: "sqlite:///./e2e_kinetiq.db",
        JWT_SECRET_KEY: "e2e-isolated-secret-key-at-least-32-characters",
      },
    }
  );
  children.push(backend);

  const vite = spawn(process.execPath, [viteBin, "--host", "127.0.0.1", "--port", "5173"], {
    cwd: frontendDir,
    stdio: "inherit",
  });
  children.push(vite);

  let exitCode = 1;
  try {
    await Promise.all([
      waitForUrl("http://127.0.0.1:8099/health"),
      waitForUrl("http://127.0.0.1:8000/api/health"),
      waitForUrl("http://127.0.0.1:5173"),
    ]);

    const extraArgs = process.argv.slice(2);
    exitCode = await new Promise((resolve) => {
      const pw = spawn(process.execPath, [playwrightBin, "test", ...extraArgs], {
        cwd: frontendDir,
        stdio: "inherit",
        env: {
          ...process.env,
          E2E_MANAGED: "1",
        },
      });
      pw.on("close", (code) => resolve(code ?? 1));
    });
  } finally {
    for (const child of children) {
      killTree(child);
    }
    if (fs.existsSync(e2eDbPath)) {
      try {
        fs.rmSync(e2eDbPath, { force: true });
      } catch {
        // ignore if locked briefly
      }
    }
  }

  process.exit(exitCode);
}

main().catch((err) => {
  console.error(err);
  for (const child of children) {
    killTree(child);
  }
  process.exit(1);
});
