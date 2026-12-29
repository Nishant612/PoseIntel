// Live Compose check, separate from the fixture specs.
const { chromium, expect } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");
async function check() {
  const config = Object.fromEntries(
    fs
      .readFileSync(path.join(__dirname, "../.phase10/demo.env"), "utf8")
      .trim()
      .split(/\r?\n/)
      .map((line) => line.split("=")),
  );
  const browser = await chromium.launch({ channel: "chrome" });
  try {
    const page = await browser.newPage();
    await page.goto("http://127.0.0.1:3301");
    await page.getByLabel("Email").fill(config.DEMO_EMAIL);
    await page.getByLabel("Password").fill(config.DEMO_PASSWORD);
    const response = page.waitForResponse(
      (r) => r.url().includes("/api/events") && r.ok(),
    );
    await page.getByRole("button", { name: "Sign in" }).click();
    expect((await (await response).json()).length).toBeGreaterThan(0);
    await page.getByRole("button", { name: "Cameras", exact: true }).click();
    await expect(page.getByText("Classroom replay").first()).toBeVisible();
    console.log("Live Chrome login, events and camera verified");
    if (process.argv.includes("--screenshots")) {
      const dir = path.join(__dirname, "../docs/final");
      fs.mkdirSync(dir, { recursive: true });
      const click = (name) =>
        page.getByRole("button", { name, exact: true }).click();
      const capture = async (name) => {
        await page.evaluate(() => document.fonts.ready);
        await page.screenshot({
          path: path.join(dir, name + ".png"),
          animations: "disabled",
        });
      };
      await page.setViewportSize({ width: 1440, height: 1000 });
      await click("Overview");
      await expect(page.locator(".recharts-surface").first()).toBeVisible();
      await page.waitForTimeout(1800);
      await capture("overview");
      await click("Cameras");
      await page.locator("summary").click();
      await expect(page.getByLabel("Source alias")).toBeVisible();
      await capture("cameras");
      await click("Events");
      await expect(page.locator("tbody tr").first()).toBeVisible();
      await capture("events");
      await click("Previews");
      await page
        .getByLabel("Local video")
        .setInputFiles(
          path.join(
            __dirname,
            "../Posture Detection/data/raw_videos/classroom_video.mp4",
          ),
        );
      const playable = await page.locator("video").evaluate(async (video) => {
        try {
          video.muted = true;
          await video.play();
          video.pause();
          return video.videoWidth > 0;
        } catch {
          return false;
        }
      });
      console.log("Chrome clip playback", playable);
      await page.setViewportSize({ width: 390, height: 844 });
      await click("Overview");
      await page.waitForTimeout(1800);
      await capture("mobile");
      expect(
        await page.evaluate(() => document.documentElement.scrollWidth),
      ).toBeLessThanOrEqual(390);
      console.log("Desktop and mobile screenshots saved");
    }
  } finally {
    await browser.close();
  }
}
check().catch((error) => {
  console.error(error.message);
  process.exitCode = 1;
});
