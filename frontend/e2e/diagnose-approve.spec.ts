import { expect, test } from "@playwright/test";

import { storageState } from "./fixtures";

test.use({ storageState: storageState("technician") });

test("technician diagnoses an incident, an administrator approves, the run completes", async ({
  page,
  browser,
}) => {
  // A fresh incident on the reference scenario (EQ-104 offline after a firmware update).
  const created = await page.request.post("/api/v1/incidents", {
    headers: { "X-Requested-With": "fieldops-web" },
    data: {
      equipment_tag: "EQ-104",
      type: "DATA_ACQUISITION_FAILURE",
      severity: "HIGH",
      description: "Logger stopped sending data after the firmware update.",
    },
  });
  expect(created.status()).toBe(201);
  const { reference } = (await created.json()) as { reference: string };

  // 1. The technician starts the diagnosis; progress streams in over SSE.
  await page.goto(`/incidents/${reference}`);
  await page.getByRole("button", { name: "Diagnose with AI" }).click();
  const steps = page.getByRole("list", { name: "Agent steps" });
  await expect(steps).toContainText("Identified the equipment");
  await expect(steps).toContainText("get_equipment");

  // 2. The run pauses: the proposed intervention needs a human decision.
  const approval = page.getByTestId("approval-required");
  await expect(approval).toBeVisible({ timeout: 30_000 });
  const intervention = (await approval.locator("a.font-mono").innerText()).trim();
  expect(intervention).toMatch(/^INT-\d{4}-\d+$/);
  await expect(page.getByTestId("run-console")).toHaveAttribute("data-phase", "waiting_approval");

  // 3. An administrator approves it in the approval center.
  const admin = await browser.newContext({ storageState: storageState("admin") });
  const adminPage = await admin.newPage();
  await adminPage.goto("/approvals");
  const row = adminPage.getByTestId(`intervention-${intervention}`);
  await row.getByRole("button", { name: "Review" }).click();
  const dialog = adminPage.getByRole("dialog");
  await expect(dialog).toContainText(reference);
  await dialog.getByLabel("Comment (required)").fill("Rollback approved per the bulletin.");
  await dialog.getByRole("button", { name: "Approve" }).click();
  await expect(dialog).toBeHidden();
  await adminPage.getByRole("tab", { name: "All" }).click();
  await expect(adminPage.getByTestId(`intervention-${intervention}`)).toBeVisible();
  await admin.close();

  // 4. The technician's page picks the decision up and shows the final report.
  const report = page.getByTestId("report");
  await expect(report).toBeVisible({ timeout: 45_000 });
  await expect(page.getByTestId("run-console")).toHaveAttribute("data-phase", "completed");
  await expect(report).toContainText("Probable causes");
  await expect(page.getByTestId("execution")).toContainText("Executed");
  await expect(page.getByTestId("execution")).toContainText("simulated");
});
