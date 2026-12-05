// Renders the SENTINEL brand images from the HTML sources in this folder.
// Usage (from the repo root, after `cd web && npm ci`): node docs/brand/src/render.mjs
import { createRequire } from "node:module";
import { fileURLToPath } from "node:url";
import path from "node:path";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");
const here = path.dirname(fileURLToPath(import.meta.url));
const jobs = [
  ["social-preview.html", "social-preview.png", 1280, 640, 1], // GitHub social preview: exactly 1280x640
  ["banner.html", "banner.png", 1280, 300, 2],
];
const browser = await chromium.launch();
for (const [src, out, width, height, scale] of jobs) {
  const page = await browser.newPage({ viewport: { width, height }, deviceScaleFactor: scale });
  await page.goto("file://" + path.join(here, src));
  await page.evaluate(() => document.fonts.ready);
  await page.screenshot({ path: path.join(here, "..", out) });
  console.log("wrote", out);
}
await browser.close();
