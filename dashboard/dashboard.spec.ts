import { test, expect } from "@playwright/test";
test.beforeEach(async ({ page }) => {
  await page.route("**/api/dashboard", (route) =>
    route.fulfill({
      json: {
        admin: true,
        total: 0,
        ready: 0,
        failed: 0,
        rate: null,
        storage: 0,
        jobs: 0,
        limits: { maxBytes: 100 },
        activity: [],
        distribution: [],
      },
    }),
  );
});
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
      if (key === "dashboard") return route.fallback();
      if (key === "videos")
        return route.fulfill({ json: { items: [], total: 0 } });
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
    await click("Existing analysis");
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
        await expect(
          page.getByRole("cell", { name: "standing" }),
        ).toBeVisible();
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

test("admin actions preserve authentication and report denied writes", async ({
  page,
}) => {
  const writes: unknown[] = [];
  await page.route("**/api/**", async (route) => {
    const req = route.request();
    const key = new URL(req.url()).pathname.split("/").pop();
    if (key === "login")
      return route.fulfill({ json: { accessToken: "operator" } });
    if (key === "dashboard") return route.fallback();
    if (key === "videos")
      return route.fulfill({ json: { items: [], total: 0 } });
    expect(req.headers().authorization).toBe("Bearer operator");
    if (req.method() !== "GET") {
      writes.push([key, req.method(), req.postDataJSON()]);
      return route.fulfill({
        status: key === "organization" ? 403 : 201,
        json: {},
      });
    }
    const row = {
      id: "test-id",
      name: "Demo",
      label: "writing",
      createdAt: new Date().toISOString(),
    };
    return route.fulfill({
      json: key === "organization" ? row : key === "events" ? [row] : [],
    });
  });
  await page.goto("/");
  await page.getByLabel("Email").fill("test@example.org");
  await page.getByLabel("Password").fill("local-fixture");
  const click = (name: string) =>
    page.getByRole("button", { name, exact: true }).click();
  await click("Sign in");
  await click("Existing analysis");
  await click("Cameras");
  await page
    .locator("summary")
    .filter({ hasNotText: "About existing" })
    .click();
  await page.getByLabel("Name", { exact: true }).fill("West");
  await page.getByLabel("Source alias").fill("west-1");
  await click("Register camera");
  await expect(page.getByText(/Camera registered/)).toBeVisible();
  await click("Alerts");
  await page
    .locator("summary")
    .filter({ hasNotText: "About existing" })
    .click();
  await page.getByLabel("Observation").selectOption("test-id");
  await page.getByLabel("Message").fill("Review");
  await click("Create alert");
  await expect(page.getByText("Saved.")).toBeVisible();
  await click("Organization");
  await page
    .locator("summary")
    .filter({ hasNotText: "About existing" })
    .click();
  await page.getByLabel("Name", { exact: true }).fill("North");
  await click("Rename organization");
  await expect(page.getByText("Administrator access required.")).toBeVisible();
  expect(writes).toEqual([
    ["cameras", "POST", { name: "West", kind: "FILE", source: "west-1" }],
    ["alerts", "POST", { eventId: "test-id", message: "Review" }],
    ["organization", "PATCH", { name: "North" }],
  ]);
});
