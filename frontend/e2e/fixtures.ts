import { expect, type Page } from "@playwright/test";

/** Seeded demo accounts (synthetic data; password from E2E_USER_PASSWORD). */
export const USERS = {
  technician: "taylor.kim@fieldops.example",
  engineer: "sam.rivera@fieldops.example",
  admin: "alex.morgan@fieldops.example",
  engineer2: "jordan.lee@fieldops.example",
} as const;
export type Role = keyof typeof USERS;

export const PASSWORD = process.env.E2E_USER_PASSWORD ?? "";

/** Saved sessions: each role signs in once (the API limits logins per account). */
export const storageState = (role: Role) => `e2e/.auth/${role}.json`;

export async function signIn(page: Page, email: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Email").fill(email);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

export async function expectSignedIn(page: Page) {
  await expect(page.getByRole("navigation", { name: "Main" })).toBeVisible();
}
