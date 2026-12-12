import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

// Generates docs/screenshots (run with SCREENSHOT_DIR=../docs/screenshots) and scans dark/mobile variants with axe.
const DIR = process.env.SCREENSHOT_DIR;
const PASSWORD = process.env.DEMO_PASSWORD ?? "Sentinels!Demo2026";
const VARIANTS = [
  { name: "desktop", width: 1440, height: 900, scheme: "light" as const },
  { name: "desktop", width: 1440, height: 900, scheme: "dark" as const },
  { name: "mobile", width: 390, height: 844, scheme: "light" as const },
  { name: "mobile", width: 390, height: 844, scheme: "dark" as const },
];

test.skip(!DIR, "set SCREENSHOT_DIR to generate screenshots");

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/dashboard/);
}

for (const v of VARIANTS) {
  test(`screens ${v.name} ${v.scheme}`, async ({ page }) => {
    await page.setViewportSize({ width: v.width, height: v.height });
    await page.emulateMedia({ colorScheme: v.scheme, reducedMotion: "reduce" });
    const violations: string[] = [];
    const shot = async (id: string) => {
      await page.waitForLoadState("networkidle");
      await page.mouse.move(0, v.height - 1);
      const res = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
      for (const x of res.violations.filter((x) => x.impact === "serious" || x.impact === "critical"))
        violations.push(`${id}: ${x.id} ${x.nodes.map((n) => n.target.join(" ")).slice(0, 2).join(", ")}`);
      await page.screenshot({ path: `${DIR}/${id}-${v.name}-${v.scheme}.png`, fullPage: true });
    };
    await page.goto("/login");
    await shot("login");
    await login(page, "admin");
    await shot("dashboard");
    await page.goto("/tickets");
    await shot("tickets");
    await page.locator("tbody tr a").first().click();
    await page.waitForURL(/tickets\/\d+/);
    await expect(page.locator("article").first()).toBeVisible();
    await shot("ticket-detail");
    await page.goto("/submit");
    await shot("submit");
    await page.goto("/audit");
    await page.getByRole("button", { name: /Verify chain/ }).click();
    await shot("audit");
    await page.goto("/security");
    await shot("security");
    await page.goto("/dashboard");
    await page.locator("tbody a").first().click();
    await page.waitForURL(/departments\//);
    await shot("department");
    expect(violations).toEqual([]);
  });
}
