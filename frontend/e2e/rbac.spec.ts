import { expect, test } from "@playwright/test";

import { storageState } from "./fixtures";

test.describe("technician", () => {
  test.use({ storageState: storageState("technician") });

  test("does not see actions their role cannot perform", async ({ page }) => {
    await page.goto("/");
    const nav = page.getByRole("navigation", { name: "Main" });
    await expect(nav.getByRole("link", { name: "Assistant" })).toBeVisible();
    await expect(nav.getByRole("link", { name: "Observability" })).toHaveCount(0);

    await page.goto("/knowledge");
    await expect(page.getByRole("heading", { name: "Knowledge base" })).toBeVisible();
    await expect(page.getByRole("button", { name: "Upload document" })).toHaveCount(0);

    await page.goto("/approvals");
    await page.getByRole("tab", { name: "All" }).click();
    await expect(page.getByRole("button", { name: "View" }).first()).toBeVisible();
    await expect(page.getByRole("button", { name: "Review" })).toHaveCount(0);

    // Opening an intervention explains why there is no decision button.
    await page
      .getByRole("row")
      .filter({ hasText: "Pending approval" })
      .first()
      .getByRole("button", { name: "View" })
      .click();
    await expect(page.getByRole("dialog")).toContainText("Your role cannot approve");
    await expect(page.getByRole("dialog").getByRole("button", { name: "Approve" })).toHaveCount(0);
  });

  test("a page reached directly still refuses", async ({ page }) => {
    await page.goto("/observability");
    await expect(page.getByText("Not available for your role")).toBeVisible();
  });
});

test.describe("engineer", () => {
  test.use({ storageState: storageState("engineer") });

  test("sees engineering actions", async ({ page }) => {
    await page.goto("/knowledge");
    await expect(page.getByRole("button", { name: "Upload document" })).toBeVisible();
    const nav = page.getByRole("navigation", { name: "Main" });
    await nav.getByRole("link", { name: "Observability" }).click();
    await expect(page.getByRole("heading", { name: "Observability" })).toBeVisible();
    await expect(page.getByTestId("run-metrics")).toContainText("Approval rate");
  });
});
