import { test, expect } from "@playwright/test";
import { Failure, retry } from "./app/transfer";
test("backoff is bounded and validation errors never retry", async () => {
  const delays: number[] = [];
  let attempts = 0;
  await expect(
    retry(
      async () => {
        attempts++;
        throw new Failure("busy", 503);
      },
      new AbortController().signal,
      (n) => delays.push(n),
    ),
  ).rejects.toThrow("busy");
  expect(delays).toEqual([2, 4, 8]);
  expect(attempts).toBe(4);
  await expect(
    retry(
      async () => {
        throw new Failure("invalid", 400);
      },
      new AbortController().signal,
      (n) => delays.push(n),
    ),
  ).rejects.toThrow("invalid");
  expect(delays).toHaveLength(3);
});
for (const width of [390, 1366])
  test("upload, inventory and filters " + width, async ({ page }) => {
    await page.setViewportSize({ width, height: 850 });
    const parts: number[] = [];
    const metrics = {
      admin: true,
      active: false,
      total: 0,
      ready: 0,
      failed: 0,
      jobs: 0,
      storage: 0,
      rate: null,
      activity: [],
      distribution: [],
      limits: { maxBytes: 50000000 },
    };
    await page.route("**/api/**", async (route) => {
      const req = route.request(),
        key = new URL(req.url()).pathname.split("/").pop();
      const body = req.postDataJSON?.bind(req);
      if (key === "login")
        return route.fulfill({ json: { accessToken: "fixture" } });
      if (key === "initiate") expect(body().sha256).toMatch(/^[a-f0-9]{64}$/);
      if (key === "parts") parts.push(body().number);
      if (key === "put")
        return route.fulfill({ headers: { ETag: '"opaque"' }, body: "" });
      const data = {
        login: {},
        dashboard: metrics,
        devices: [],
        videos: {
          items: [
            {
              id: "sample",
              filename: "test.mp4",
              size: 33,
              createdAt: new Date().toISOString(),
              job: "IDLE",
              status: "PAUSED",
              progress: 30,
            },
          ],
          total: 1,
        },
        resume: {
          id: "sample",
          status: "UPLOADING",
          chunk: 10,
          completed: [2, 3],
        },
        initiate: {
          id: "sample",
          status: "UPLOADING",
          chunk: 10,
          completed: [],
        },
        presign: { url: "http://127.0.0.1:3001/api/put" },
      };
      return route.fulfill({ json: data[key] || {} });
    });
    await page.goto("/");
    await page.getByLabel("Email").fill("admin@example.org");
    await page.getByLabel("Password").fill("temporary-fixture");
    const click = (name: string) =>
      page.getByRole("button", { name, exact: true }).click();
    await click("Sign in");
    await expect(page.getByText("Total videos")).toBeVisible();
    await click("Devices");
    await expect(page.getByText("No devices registered yet.")).toBeVisible();
    await click("Upload video");
    await page.getByLabel("Video file").setInputFiles({
      name: "test.mp4",
      mimeType: "video/mp4",
      buffer: Buffer.from("0000ftypmp42abcdefghijklmno123456"),
    });
    await click("Start upload");
    await expect(
      page.getByRole("heading", { name: "Video library" }),
    ).toBeVisible();
    expect(parts.sort()).toEqual([1, 2, 3, 4]);
    parts.length = 0;
    await page.reload();
    await page.getByLabel("Email").fill("admin@example.org");
    await page.getByLabel("Password").fill("temporary-fixture");
    await click("Sign in");
    await click("Resume");
    await page.getByLabel("Video file").setInputFiles({
      name: "test.mp4",
      mimeType: "video/mp4",
      buffer: Buffer.from("0000ftypmp42abcdefghijklmno123456"),
    });
    await click("Resume upload");
    await expect(
      page.getByRole("heading", { name: "Video library" }),
    ).toBeVisible();
    expect(parts.sort()).toEqual([1, 4]);
    await page.getByLabel("Search filename").fill("clip");
    expect(
      await page.evaluate(() => document.documentElement.scrollWidth),
    ).toBeLessThanOrEqual(width);
  });
