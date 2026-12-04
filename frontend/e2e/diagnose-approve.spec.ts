import { expect, test } from "@playwright/test";

import { storageState } from "./fixtures";

test.use({ storageState: storageState("technician") });

test("technician diagnoses an incident, an administrator approves, the run completes", async ({
  page,
  browser,
}) => {
  // 1. The technician reports the reference scenario (EQ-104 offline after a firmware
  //    update), lands on the new incident, and starts the diagnosis over SSE.
  await page.goto("/incidents");
  await page.getByRole("button", { name: "Report incident" }).click();
  const form = page.getByRole("dialog");
  await form.getByLabel("Equipment tag").fill("EQ-104");
  await form.getByLabel("Type").selectOption("DATA_ACQUISITION_FAILURE");
  await form.getByLabel("Severity").selectOption("HIGH");
  await form
    .getByLabel("Description")
    .fill("Logger stopped sending data after the firmware update.");
  await form.getByRole("button", { name: "Report", exact: true }).click();
  await expect(page).toHaveURL(/\/incidents\/INC-\d{4}-\d+$/);
  const reference = page.url().split("/").pop() ?? "";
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
