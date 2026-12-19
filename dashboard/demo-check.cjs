// Live Compose check, separate from the fixture specs.
const { chromium, expect } = require("@playwright/test");
const fs = require("node:fs");
const path = require("node:path");
async function check() {
  const config = Object.fromEntries(fs.readFileSync(path.join(__dirname, "../.phase10/demo.env"), "utf8")
    .trim().split(/\r?\n/).map(line => line.split("=")));
  const browser = await chromium.launch({channel: "chrome"});
  try {
    const page = await browser.newPage();
    await page.goto("http://127.0.0.1:3301");
    await page.getByLabel("Email").fill(config.DEMO_EMAIL);
    await page.getByLabel("Password").fill(config.DEMO_PASSWORD);
    const response = page.waitForResponse(r => r.url().includes("/api/events") && r.ok());
    await page.getByRole("button", { name: "Sign in" }).click();
    expect((await (await response).json()).length).toBeGreaterThan(0);
    await page.getByRole("button", { name: "Cameras", exact: true }).click();
    await expect(page.getByText("Classroom replay").first()).toBeVisible();
    console.log("Live Chrome login, events and camera verified");
  } finally {
    await browser.close();
  }
}
check().catch(error => {console.error(error.message); process.exitCode = 1;});
