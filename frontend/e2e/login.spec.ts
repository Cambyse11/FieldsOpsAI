import { expect, test } from "@playwright/test";

import { expectSignedIn, signIn, USERS } from "./fixtures";

test.describe("login", () => {
  test("unauthenticated pages redirect to the login page", async ({ page }) => {
    await page.goto("/approvals");
    await expect(page).toHaveURL(/\/login\?next=%2Fapprovals/);
  });

  test("wrong password shows an error and stays signed out", async ({ page }) => {
    await signIn(page, USERS.engineer2, "not-the-right-password");
    await expect(page.getByText("Invalid email or password.")).toBeVisible();
    await expect(page).toHaveURL(/\/login/);
  });

  test("signs in, returns to the requested page, and signs out", async ({ page }) => {
    await page.goto("/incidents");
    await expect(page).toHaveURL(/\/login\?next=/);
    await page.getByLabel("Email").fill(USERS.engineer2);
    await page.getByLabel("Password").fill(process.env.E2E_USER_PASSWORD ?? "");
    await page.getByRole("button", { name: "Sign in" }).click();

    await expect(page).toHaveURL(/\/incidents$/);
    await expectSignedIn(page);
    await expect(page.getByRole("heading", { name: "Incidents" })).toBeVisible();

    await page.getByRole("button", { name: "Account menu" }).click();
    await page.getByRole("menuitem", { name: "Sign out" }).click();
    await expect(page).toHaveURL(/\/login/);
    await page.goto("/");
    await expect(page).toHaveURL(/\/login/);
  });
});
