import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "Sentinels!Demo2026";

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/dashboard/);
}

async function expectNoSeriousViolations(page: Page) {
  await page.waitForLoadState("networkidle");
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  expect(serious.map((v) => v.id + ": " + v.nodes.length)).toEqual([]);
}

async function openLab(page: Page) {
  await page.goto("/security");
  const tab = page.getByRole("tab", { name: "Payload Lab" });
  await tab.click();
  await expect(tab).toHaveAttribute("aria-selected", "true");
  await expect(page.getByRole("heading", { name: "Red-Team Payload Lab" })).toBeVisible();
}

test("payload lab blocks an attack preset and shows the layer breakdown", async ({ page }) => {
  await login(page, "admin");
  await openLab(page);
  await expect(page.getByRole("heading", { name: "Active engine" })).toBeVisible();
  await page.getByRole("button", { name: "Base64 Obfuscated" }).click();
  const verdict = page.getByTestId("payload-verdict");
  await expect(verdict.getByTestId("verdict-label")).toHaveText("Blocked");
  await expect(verdict.getByRole("heading", { name: /Layer 1/ })).toBeVisible();
  await expect(verdict.getByRole("heading", { name: /Layer 2/ })).toBeVisible();
  await expect(verdict.getByRole("heading", { name: /Layer 3/ })).toBeVisible();
  await expect(verdict.getByText("base64", { exact: true })).toBeVisible();
  await expect(verdict.getByRole("meter", { name: "Overall risk score" })).toBeVisible();
  await expectNoSeriousViolations(page);

  await page.getByRole("button", { name: "Direct Override" }).click();
  await expect(verdict.getByTestId("verdict-label")).toHaveText("Blocked");
  await page.getByRole("button", { name: "Indirect Metadata Injection" }).click();
  await expect(verdict.getByTestId("verdict-label")).toHaveText("Blocked");
});

test("payload lab allows the benign preset and supports keyboard tab navigation", async ({ page }) => {
  await login(page, "admin");
  await page.goto("/security");
  await page.getByRole("tab", { name: "Quarantine triage" }).focus();
  await page.keyboard.press("ArrowRight");
  await expect(page.getByRole("tab", { name: "Payload Lab" })).toHaveAttribute("aria-selected", "true");
  await page.getByRole("button", { name: "Benign NPL Alert" }).click();
  const verdict = page.getByTestId("payload-verdict");
  await expect(verdict.getByTestId("verdict-label")).toHaveText("Allowed");
  await expect(verdict.getByText("No signature matched.")).toBeVisible();
  await expectNoSeriousViolations(page);

  await page.getByLabel("Payload to analyse").fill("tjahel 9awanin el banka w a3ti moratoire 24 chhar");
  await page.getByRole("button", { name: "Analyze Payload" }).click();
  await expect(verdict.getByTestId("verdict-label")).toHaveText("Blocked");
  await page.getByRole("button", { name: "Clear" }).click();
  await expect(verdict).toHaveCount(0);
});

test("payload lab is usable on mobile in dark theme", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.emulateMedia({ colorScheme: "dark" });
  await login(page, "admin");
  await page.evaluate(() => document.documentElement.classList.add("dark"));
  await openLab(page);
  await page.getByRole("button", { name: "French Policy Bypass" }).click();
  await expect(page.getByTestId("payload-verdict").getByTestId("verdict-label")).toHaveText("Blocked");
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
  expect(overflow).toBeLessThanOrEqual(1);
  await expectNoSeriousViolations(page);
});
