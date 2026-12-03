import { test as setup } from "@playwright/test";

import { expectSignedIn, signIn, storageState, USERS, type Role } from "./fixtures";

for (const role of ["technician", "engineer", "admin"] satisfies Role[]) {
  setup(`sign in as ${role}`, async ({ page }) => {
    await signIn(page, USERS[role]);
    await expectSignedIn(page);
    await page.context().storageState({ path: storageState(role) });
  });
}
