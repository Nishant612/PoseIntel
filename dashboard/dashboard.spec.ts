import { test, expect } from "@playwright/test";
for (const width of [390, 1366])
  test("operations " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    let status = 200;
    const row = {
      id: "record-123",
      name: "Lab",
      sessionId: "record-123",
      cameraId: "record-123",
      workerId: "record-123",
      label: "standing",
      confidence: 0.9,
      trackId: 1,
      createdAt: new Date().toISOString(),
      kind: "FILE",
      capacity: 2,
      source: "north",
    };
    await page.route("**/api/**", (route) => {
      const req = route.request(),
        key = new URL(req.url()).pathname.split("/").pop();
      if (key === "login")
        return route.fulfill({ json: { accessToken: "test" } });
      expect(req.headers().authorization).toBe("Bearer test");
      return route.fulfill({
        status,
        json: key === "organization" ? row : key === "alerts" ? [] : [row],
      });
    });
    await page.goto("/");
    await page.getByLabel("Email").fill("user@example.org");
    await page.getByLabel("Password").fill("temporary-fixture");
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await click("Sign in");
    await expect(page.getByText("90.0%")).toBeVisible();
    for (const name of [
      "Organization",
      "Cameras",
      "Previews",
      "Events",
      "Analytics",
      "Workers",
      "Sessions",
      "Alerts",
      "Settings",
    ]) {
      await click(name);
      await expect(
        page.getByRole("heading", { name, exact: true, level: 1 }),
      ).toBeVisible();
      if (name === "Previews")
        await expect(page.getByRole("cell", { name: "standing" })).toBeVisible();
      if (name === "Analytics")
        await expect(page.locator(".recharts-surface").first()).toBeVisible();
      if (name === "Alerts")
        await expect(
          page.getByText("No alerts in this selection."),
        ).toBeVisible();
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(width);
    }
    await page.getByRole("combobox").selectOption("5");
    status = 503;
    await click("Refresh");
    await expect(page.getByText(/Connection lost/)).toBeVisible();
    status = 200;
    await expect(page.getByText(/Connection lost/)).toHaveCount(0, {
      timeout: 9000,
    });
    status = 401;
    await click("Refresh");
    await expect(page.getByText(/Session expired/)).toBeVisible();
  });

