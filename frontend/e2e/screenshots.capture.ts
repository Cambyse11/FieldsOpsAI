import { expect, test, type Page } from "@playwright/test";

import { storageState } from "./fixtures";

/** Captures docs/screenshots/*.png. Run with playwright.screenshots.config.ts. */
const OUT = "../docs/screenshots";
const shot = (page: Page, name: string) =>
  page.screenshot({ path: `${OUT}/${name}.png`, animations: "disabled" });

test.describe.configure({ mode: "serial" });

test("sign-in page", async ({ page }) => {
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await shot(page, "01-login");
});

test.describe("as an engineer", () => {
  test.use({ storageState: storageState("engineer") });

  test("dashboard", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await shot(page, "02-dashboard");
  });

  test("equipment detail with telemetry", async ({ page }) => {
    await page.goto("/equipment/EQ-104");
    await expect(page.getByRole("group", { name: "Time window" })).toBeVisible();
    await page.waitForLoadState("networkidle");
    await shot(page, "07-equipment-telemetry");
  });

  test("knowledge base search with citations", async ({ page }) => {
    await page.goto("/knowledge");
    await page.getByLabel("Search query").fill("logger stopped transmitting after firmware update");
    await page.getByRole("button", { name: "Search" }).click();
    await expect(page.getByRole("list", { name: "Search results" })).toBeVisible({
      timeout: 60_000,
    });
    await shot(page, "08-knowledge-search");
  });
});

test.describe("diagnosis, approval and report", () => {
  test.use({ storageState: storageState("technician") });

  test("assistant run, approval center, final report", async ({ page, browser }) => {
    // The agent submits a proposal only against an open incident: report one first.
    const created = await page.request.post("/api/v1/incidents", {
      headers: { "X-Requested-With": "fieldops-web" },
      data: {
        equipment_tag: "EQ-104",
        type: "DATA_ACQUISITION_FAILURE",
        severity: "HIGH",
        description: "Logger stopped sending data after this morning's firmware update.",
      },
    });
    expect(created.status()).toBe(201);
    await page.goto("/assistant");
    await page
      .getByLabel("Message")
      .fill(
        "EQ-104 has stopped transmitting data since this morning's firmware update. " +
          "Identify the probable cause and prepare an intervention.",
      );
    await page.getByLabel("Message").press("Enter");
    const approval = page.getByTestId("approval-required");
    await expect(approval).toBeVisible({ timeout: 90_000 });
    await approval.evaluate((el) => el.scrollIntoView({ block: "end" }));
    await shot(page, "03-assistant-waiting-approval");
    const intervention = (await approval.locator("a.font-mono").innerText()).trim();

    const admin = await browser.newContext({
      storageState: storageState("admin"),
      viewport: { width: 1440, height: 900 },
    });
    const adminPage = await admin.newPage();
    await adminPage.goto("/approvals");
    await adminPage
      .getByTestId(`intervention-${intervention}`)
      .getByRole("button", { name: "Review" })
      .click();
    const dialog = adminPage.getByRole("dialog");
    await dialog
      .getByLabel("Comment (required)")
      .fill("Rollback approved per the vendor bulletin.");
    await shot(adminPage, "04-approval-review");
    await dialog.getByRole("button", { name: "Approve" }).click();
    await expect(dialog).toBeHidden();

    const report = page.getByTestId("report");
    await expect(report).toBeVisible({ timeout: 60_000 });
    await expect(page.getByTestId("execution")).toContainText("Executed");
    await report.scrollIntoViewIfNeeded();
    await shot(page, "05-report");
    await page.screenshot({ path: `${OUT}/06-report-full.png`, fullPage: true });

    await adminPage.goto("/observability");
    await adminPage.waitForLoadState("networkidle");
    await expect(adminPage.getByRole("heading", { level: 1 })).toBeVisible();
    await shot(adminPage, "09-observability");
    await admin.close();
  });

  test("incident list", async ({ page }) => {
    await page.goto("/incidents");
    await page.waitForLoadState("networkidle");
    await shot(page, "10-incidents");
  });
});
