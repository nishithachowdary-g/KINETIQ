import { defineConfig, devices } from "@playwright/test";
import path from "node:path";

const pythonBin =
  process.platform === "win32"
    ? path.resolve("..", "backend", ".venv", "Scripts", "python.exe")
    : "python3";

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  use: {
    baseURL: "http://127.0.0.1:5173",
    trace: "on-first-retry",
    acceptDownloads: true,
  },
  projects: [
    {
      name: "chromium",
      use: { ...devices["Desktop Chrome"] },
    },
  ],
  ...(process.env.E2E_MANAGED === "1"
    ? {}
    : {
        webServer: [
          {
            command: "node e2e/mock-target.mjs",
            url: "http://127.0.0.1:8099/health",
            reuseExistingServer: false,
            timeout: 15_000,
          },
          {
            command: `"${pythonBin}" -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 1`,
            cwd: path.resolve("..", "backend"),
            url: "http://127.0.0.1:8000/api/health",
            reuseExistingServer: false,
            timeout: 30_000,
            env: {
              ...process.env,
              ALLOW_PRIVATE_TARGETS: "true",
              DATABASE_URL: "sqlite:///./e2e_kinetiq.db",
              JWT_SECRET_KEY: "e2e-isolated-secret-key-at-least-32-characters",
            },
          },
          {
            command: "node ./node_modules/vite/bin/vite.js --host 127.0.0.1 --port 5173",
            url: "http://127.0.0.1:5173",
            reuseExistingServer: false,
            timeout: 30_000,
          },
        ],
      }),
});
