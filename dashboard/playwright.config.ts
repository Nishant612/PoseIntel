import { defineConfig } from "@playwright/test";
export default defineConfig({
  use: { channel: "chrome", baseURL: "http://127.0.0.1:3001" },
  webServer: { command: "npm run start", url: "http://127.0.0.1:3001" },
});
