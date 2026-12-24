// Lighthouse audit of the console, including authenticated pages.
// The access token lives in sessionStorage (per tab), so a user flow logs in once and then
// navigates within the same tab with storage reset disabled.
// Usage: BASE_URL=http://localhost:3000 CHROME_PATH=/path/to/chrome node scripts/lighthouse.mjs
import { writeFileSync, mkdirSync } from "node:fs";
import puppeteer from "puppeteer-core";
import { startFlow } from "lighthouse";

const BASE = process.env.BASE_URL ?? "http://localhost:3000";
const USER = process.env.LH_USER ?? "admin";
const PASSWORD = process.env.DEMO_PASSWORD ?? "Sentinels!Demo2026";
const MIN = { accessibility: 0.9, "best-practices": 0.9, seo: 0.9 };
const PAGES = ["/dashboard", "/tickets", "/customers", "/customers/CUST-SAM-003", "/submit", "/audit", "/security"];
const OUT = process.env.LH_OUT ?? "lighthouse-results";

const browser = await puppeteer.launch({ executablePath: process.env.CHROME_PATH, headless: true, args: ["--no-sandbox"] });
const page = await browser.newPage();
const config = { extends: "lighthouse:default", settings: { onlyCategories: ["performance", "accessibility", "best-practices", "seo"], disableStorageReset: true,
  // The console is an internal banking tool and deliberately sends robots noindex/nofollow,
  // so the crawlability audit is skipped instead of weakening that control.
  skipAudits: ["is-crawlable"], formFactor: "desktop", screenEmulation: { mobile: false, width: 1440, height: 900, deviceScaleFactor: 1, disabled: false }, throttlingMethod: "simulate" } };
const flow = await startFlow(page, { config });

await flow.navigate(BASE + "/login", { name: "/login" });
await page.type("#username", USER);
await page.type("#password", PASSWORD);
await Promise.all([page.waitForNavigation({ waitUntil: "networkidle0" }).catch(() => {}), page.click("button[type=submit]")]);
await page.waitForFunction(() => location.pathname.startsWith("/dashboard"));
for (const path of PAGES) await flow.navigate(BASE + path, { name: path });

const result = await flow.createFlowResult();
mkdirSync(OUT, { recursive: true });
writeFileSync(OUT + "/flow.html", await flow.generateReport());
const rows = [];
let failed = false;
for (const step of result.steps) {
  const c = step.lhr.categories;
  const row = { page: step.name, ...Object.fromEntries(Object.entries(c).map(([k, v]) => [k, Math.round((v.score ?? 0) * 100)])) };
  rows.push(row);
  for (const [k, min] of Object.entries(MIN)) if ((c[k]?.score ?? 0) < min) failed = true;
  for (const a of Object.values(step.lhr.audits)) if (a.score !== null && a.score < 0.9 && a.scoreDisplayMode === "binary") console.log(step.name, "flag:", a.id);
}
writeFileSync(OUT + "/scores.json", JSON.stringify(rows, null, 2));
console.table(rows);
await browser.close();
if (failed) { console.error("Lighthouse scores below threshold"); process.exit(1); }
