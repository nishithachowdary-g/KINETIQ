import { test, expect } from "@playwright/test";

const UNIQUE_EMAIL = `e2e-${Date.now()}@kinetiq.dev`;
const PASSWORD = "E2eStrongPassword123!";
const FULL_NAME = "E2E Performance Lead";

test.describe.serial("KINETIQ End-to-End Flow", () => {
  test("1-3. Startup, registration, auth persistence, logout, and login", async ({ page }) => {
    await page.goto("/");

    // Auth screen renders
    await expect(page.getByText("KINETIQ")).toBeVisible();
    await expect(page.getByRole("button", { name: "Create Account" })).toBeVisible();

    // Register new account
    await page.getByRole("button", { name: "Create Account" }).click();
    await page.getByPlaceholder("Ada Lovelace").fill(FULL_NAME);
    await page.getByPlaceholder("engineer@company.com").fill(UNIQUE_EMAIL);
    await page.getByPlaceholder("Minimum 8 characters").fill(PASSWORD);
    await page.getByRole("button", { name: "Create KINETIQ Workspace" }).click();

    // Command Center renders
    await expect(page.getByText("Traffic & Endpoint Config")).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(FULL_NAME)).toBeVisible();

    // Auth persistence across reload
    await page.reload();
    await expect(page.getByText("Traffic & Endpoint Config")).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(FULL_NAME)).toBeVisible();

    // Logout
    await page.getByTitle("Sign Out").click();
    await expect(page.getByRole("button", { name: "Enter Command Center" })).toBeVisible();

    // Login again
    await page.getByPlaceholder("engineer@company.com").fill(UNIQUE_EMAIL);
    await page.getByPlaceholder("Minimum 8 characters").fill(PASSWORD);
    await page.getByRole("button", { name: "Enter Command Center" }).click();
    await expect(page.getByText("Traffic & Endpoint Config")).toBeVisible({ timeout: 10_000 });
  });

  test("4-6, 8-9. Launch load test, receive live WebSocket telemetry, update charts, inspect history, export reports", async ({ page }) => {
    await page.goto("/");
    // Log in if not already authenticated in this test context
    const signInBtn = page.getByRole("button", { name: "Enter Command Center" });
    if (await signInBtn.isVisible()) {
      await page.getByPlaceholder("engineer@company.com").fill(UNIQUE_EMAIL);
      await page.getByPlaceholder("Minimum 8 characters").fill(PASSWORD);
      await signInBtn.click();
    }
    await expect(page.getByText("Traffic & Endpoint Config")).toBeVisible({ timeout: 10_000 });

    // Configure controlled local load test
    await page.locator('input[type="text"]').first().fill("E2E Mixed Load Run");
    await page.locator('input[type="url"]').fill("http://127.0.0.1:8099/mixed");

    // Set duration to 5s via range input (second range input)
    const ranges = page.locator('input[type="range"]');
    await ranges.nth(0).fill("4");
    await ranges.nth(1).fill("5");

    // Launch test
    await page.getByRole("button", { name: "Launch Test" }).click();

    // Live WebSocket telemetry should activate and render Recharts SVGs
    await expect(page.locator(".recharts-wrapper").first()).toBeVisible({ timeout: 15_000 });

    // Wait for completion (Launch Test button becomes enabled again)
    await expect(page.getByRole("button", { name: "Launch Test" })).toBeEnabled({ timeout: 20_000 });

    // Navigate to Diagnostics & verify report exports (JSON, CSV, Markdown)
    await page.getByRole("button", { name: "Diagnostics" }).click();
    await expect(page.getByText("Intelligent Diagnostics — E2E Mixed Load Run")).toBeVisible({ timeout: 10_000 });

    const [mdDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "Markdown" }).click(),
    ]);
    expect(mdDownload.suggestedFilename()).toMatch(/kinetiq-report-\d+\.md$/);

    const [jsonDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "JSON" }).click(),
    ]);
    expect(jsonDownload.suggestedFilename()).toMatch(/kinetiq-report-\d+\.json$/);

    const [csvDownload] = await Promise.all([
      page.waitForEvent("download"),
      page.getByRole("button", { name: "CSV Telemetry" }).click(),
    ]);
    expect(csvDownload.suggestedFilename()).toMatch(/kinetiq-report-\d+\.csv$/);

    // Navigate to History & Compare and verify historical retrieval + eye-icon details view
    await page.getByRole("button", { name: "History & Compare" }).click();
    await expect(page.getByText("E2E Mixed Load Run")).toBeVisible({ timeout: 10_000 });
    await page.getByTitle("Inspect Run").first().click();
    await expect(page.getByText("Test Configuration")).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText("Execution & Stored Metrics")).toBeVisible();
    await page.getByRole("button", { name: /Back to History & Compare/i }).click();
    await expect(page.getByText("Historical Test Runs & Performance Comparison")).toBeVisible();
  });

  test("7. Cooperative cancellation via Stop button", async ({ page }) => {
    await page.goto("/");
    const signInBtn = page.getByRole("button", { name: "Enter Command Center" });
    if (await signInBtn.isVisible()) {
      await page.getByPlaceholder("engineer@company.com").fill(UNIQUE_EMAIL);
      await page.getByPlaceholder("Minimum 8 characters").fill(PASSWORD);
      await signInBtn.click();
    }
    await expect(page.getByText("Traffic & Endpoint Config")).toBeVisible({ timeout: 10_000 });

    await page.locator('input[type="text"]').first().fill("E2E Cancellation Run");
    await page.locator('input[type="url"]').fill("http://127.0.0.1:8099/slow");
    const ranges = page.locator('input[type="range"]');
    await ranges.nth(0).fill("4");
    await ranges.nth(1).fill("30");

    await page.getByRole("button", { name: "Launch Test" }).click();

    // Wait for Stop button and click it
    const stopBtn = page.getByRole("button", { name: "Stop" });
    await expect(stopBtn).toBeVisible({ timeout: 10_000 });
    await page.waitForTimeout(1200);
    await stopBtn.click();

    // Test should stop promptly (well before 30s)
    await expect(page.getByRole("button", { name: "Launch Test" })).toBeEnabled({ timeout: 10_000 });

    // Verify status in History
    await page.getByRole("button", { name: "History & Compare" }).click();
    const row = page.locator("tr", { hasText: "E2E Cancellation Run" });
    await expect(row).toBeVisible({ timeout: 10_000 });
    await expect(row.getByText("stopped", { exact: false })).toBeVisible();
  });
});
