import { test, expect } from "@playwright/test";
for (const width of [390, 1366])
  test("viewer registration " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    await page.route("**/api/auth/join", async (route) => {
      expect(Object.keys(route.request().postDataJSON()).sort()).toEqual([
        "email",
        "inviteCode",
        "password",
      ]);
      await route.fulfill({ status: 403, json: {} });
    });
    await page.goto("/");
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await click("Register");
    await page.getByLabel("Email").fill("test@example.org");
    await page.getByLabel("Invitation code").fill("example-code-for-testing");
    await page
      .getByLabel("Password", { exact: true })
      .fill("temporary-fixture");
    await click("Show characters");
    await expect(page.getByLabel("Password", { exact: true })).toHaveAttribute(
      "type",
      "text",
    );
    await page.getByLabel("Confirm password").fill("wrong");
    await click("Create account");
    await expect(page.locator("form").getByRole("alert")).toContainText(
      "match",
    );
    await page.getByLabel("Confirm password").fill("temporary-fixture");
    await click("Create account");
    await expect(page.locator("form").getByRole("alert")).toContainText(
      "invalid",
    );
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
    await click("Sign in");
    await expect(
      page.getByRole("heading", { name: "Welcome back" }),
    ).toBeVisible();
  });
