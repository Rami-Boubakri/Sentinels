import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";
import { readFileSync } from "node:fs";

const PASSWORD = process.env.DEMO_PASSWORD ?? "Sentinels!Demo2026";

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/dashboard|departments|tickets/);
}

async function expectNoSeriousViolations(page: Page) {
  // Ticket pages keep an SSE connection open, so wait for the main content instead of network idle.
  await page.waitForLoadState("load");
  await expect(page.locator("main h1, main h2").first()).toBeVisible();
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  const serious = results.violations.filter((v) => v.impact === "serious" || v.impact === "critical");
  for (const v of serious) for (const n of v.nodes.slice(0, 3)) console.log(v.id, n.target.join(" "), n.failureSummary?.split("\n").pop());
  expect(serious.map((v) => v.id + ": " + v.nodes.length)).toEqual([]);
}

async function horizontalOverflow(page: Page) {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}

test("customers list shows KPIs, charts and filters, and links to the 360 profile", async ({ page }) => {
  await login(page, "admin");
  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Customers" }).click();
  await page.waitForURL(/\/customers$/);
  await expect(page.getByRole("heading", { level: 1, name: "Customers" })).toBeVisible();
  const kpis = page.getByRole("region", { name: "Portfolio key indicators" });
  await expect(kpis.getByText("Total corporate exposure")).toBeVisible();
  await expect(kpis.getByText("Open risk tickets")).toBeVisible();
  await expect(page.getByRole("figure", { name: "Exposure by IFRS 9 stage" })).toBeVisible();
  await expect(page.getByRole("figure", { name: "Exposure by region" })).toBeVisible();
  await expect(page.locator("tbody tr").first()).toBeVisible();
  await expectNoSeriousViolations(page);

  await page.getByLabel("Search by name or customer ID").fill("samir");
  await expect(page.locator("tbody tr")).toHaveCount(1);
  await expect(page.locator("tbody tr").first()).toContainText("CUST-SAM-003");

  await Promise.all([
    page.waitForResponse((r) => r.url().includes("/api/v1/customers") && !r.url().includes("search=") && r.ok()),
    page.getByLabel("Search by name or customer ID").fill(""),
  ]);
  // Stage 1 customers always exist in the fresh demo seed data.
  await Promise.all([
    page.waitForResponse((r) => r.url().includes("/api/v1/customers") && r.url().includes("stage=1") && r.ok()),
    page.getByLabel("IFRS 9 stage", { exact: true }).selectOption("1"),
  ]);
  await expect(page.locator("tbody tr").first()).toBeVisible();
  await expect(page.locator("tbody tr").first().getByText(/^Stage 1$/)).toBeVisible();
  for (const row of await page.locator("tbody tr").all()) await expect(row.getByText(/^Stage 1$/)).toBeVisible();

  await Promise.all([
    page.waitForResponse((r) => r.url().includes("/api/v1/customers") && !r.url().includes("stage=") && r.ok()),
    page.getByRole("button", { name: "Clear filters" }).click(),
  ]);
  await Promise.all([
    page.waitForResponse((r) => r.url().includes("/api/v1/customers") && r.url().includes("segment=TPME") && r.ok()),
    page.getByLabel("Segment", { exact: true }).selectOption("TPME"),
  ]);
  await expect(page.locator("tbody tr").first()).toBeVisible();
  for (const row of await page.locator("tbody tr").all()) await expect(row).toContainText("TPME");
  await Promise.all([
    page.waitForResponse((r) => r.url().includes("/api/v1/customers") && !r.url().includes("segment=") && r.ok()),
    page.getByRole("button", { name: "Clear filters" }).click(),
  ]);

  await page.getByRole("link", { name: "Samir Logistics Group" }).focus();
  await page.keyboard.press("Enter");
  await page.waitForURL(/\/customers\/CUST-SAM-003$/);
  await expect(page.getByRole("heading", { level: 1, name: "Samir Logistics Group" })).toBeVisible();
});

test("customer 360 profile shows coverage, timeline and actions", async ({ page }) => {
  await login(page, "auditor");
  await page.goto("/customers/CUST-XYZ-001");
  await expect(page.getByRole("heading", { level: 1, name: "XYZ Industries SA" })).toBeVisible();
  await expect(page.getByRole("meter", { name: "Collateral coverage for XYZ Industries SA" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Linked tickets and department reports" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Executed and blocked actions" })).toBeVisible();
  await expectNoSeriousViolations(page);
  const ticketLink = page.locator("article a[href^='/tickets/']").first();
  await expect(ticketLink).toBeVisible();
  await ticketLink.click();
  await page.waitForURL(/\/tickets\/\d+$/);
});

test("unknown customer shows an error state", async ({ page }) => {
  await login(page, "operator");
  await page.goto("/customers/CUST-NONE-404");
  await expect(page.getByRole("alert").filter({ hasText: "Customer not found" })).toBeVisible();
});

test("department analyst can browse customers", async ({ page }) => {
  await login(page, "risque");
  await page.goto("/customers");
  await expect(page.getByRole("heading", { level: 1, name: "Customers" })).toBeVisible();
  await expect(page.locator("tbody tr").first()).toBeVisible();
});

test("auditor exports the audit trail as verifiable JSON and CSV", async ({ page }) => {
  await login(page, "auditor");
  await page.goto("/audit");
  const jsonButton = page.getByRole("button", { name: "Export JSON (Verifiable)" });
  await expect(jsonButton).toBeVisible();
  const [jsonDownload] = await Promise.all([page.waitForEvent("download"), jsonButton.click()]);
  expect(jsonDownload.suggestedFilename()).toBe("sentinels-audit-export.json");
  const bundle = JSON.parse(readFileSync((await jsonDownload.path())!, "utf8"));
  expect(bundle.chain_verification.valid).toBe(true);
  expect(bundle.entry_count).toBe(bundle.entries.length);
  expect(bundle.bundle_sha256).toMatch(/^[0-9a-f]{64}$/);
  expect(bundle.exported_by).toEqual({ username: "auditor", role: "auditor" });

  const [csvDownload] = await Promise.all([page.waitForEvent("download"), page.getByRole("button", { name: "Export CSV" }).click()]);
  expect(csvDownload.suggestedFilename()).toBe("sentinels-audit-export.csv");
  const csv = readFileSync((await csvDownload.path())!, "utf8");
  expect(csv.split("\r\n")[0]).toBe("id,created_at,event_type,entity_type,entity_id,actor,actor_role,ticket_id,department_id,details,prev_hash,hash,hmac");
  await expect(page.getByText("sentinels-audit-export.csv downloaded.")).toBeVisible();
  await expectNoSeriousViolations(page);
});

test("operator cannot see audit exports", async ({ page }) => {
  await login(page, "operator");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Audit trail" })).toHaveCount(0);
});

test("ticket page exports JSON dossier and opens the printable HTML dossier", async ({ page, context }) => {
  await login(page, "admin");
  await page.goto("/tickets");
  await page.locator("tbody tr a").first().click();
  await page.waitForURL(/tickets\/\d+/);
  const [jsonDownload] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("button", { name: "Export JSON", exact: true }).click(),
  ]);
  expect(jsonDownload.suggestedFilename()).toMatch(/^sentinels-dossier-TKT-\d{4}\.json$/);
  const dossier = JSON.parse(readFileSync((await jsonDownload.path())!, "utf8"));
  expect(dossier.dossier_sha256).toMatch(/^[0-9a-f]{64}$/);
  expect(dossier.ticket.id).toBeGreaterThan(0);

  const [popup] = await Promise.all([
    context.waitForEvent("page"),
    page.getByRole("button", { name: "Printable Dossier (HTML)" }).click(),
  ]);
  await popup.waitForLoadState("domcontentloaded");
  await expect(popup.getByRole("heading", { level: 1 })).toContainText("Ticket compliance dossier");
  await expect(popup.getByText("Dossier SHA-256:")).toBeVisible();
  await popup.close();
  await expectNoSeriousViolations(page);
});

for (const theme of ["light", "dark"] as const) {
  test(`customers pages are accessible in ${theme} theme on mobile`, async ({ page }) => {
    await page.setViewportSize({ width: 390, height: 844 });
    await page.emulateMedia({ colorScheme: theme });
    await login(page, "admin");
    await page.goto("/customers");
    if (theme === "dark") await page.evaluate(() => document.documentElement.classList.add("dark"));
    await expect(page.locator("tbody tr").first()).toBeVisible();
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await expectNoSeriousViolations(page);

    await page.goto("/customers/CUST-SAM-003");
    if (theme === "dark") await page.evaluate(() => document.documentElement.classList.add("dark"));
    await expect(page.getByRole("heading", { level: 1, name: "Samir Logistics Group" })).toBeVisible();
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await expectNoSeriousViolations(page);

    await page.goto("/audit");
    if (theme === "dark") await page.evaluate(() => document.documentElement.classList.add("dark"));
    await expect(page.getByRole("button", { name: "Export CSV" })).toBeVisible();
    expect(await horizontalOverflow(page)).toBeLessThanOrEqual(1);
    await expectNoSeriousViolations(page);
  });

  test(`customers pages are accessible in ${theme} theme on desktop`, async ({ page }) => {
    await page.emulateMedia({ colorScheme: theme });
    await login(page, "admin");
    await page.goto("/customers");
    if (theme === "dark") await page.evaluate(() => document.documentElement.classList.add("dark"));
    await expect(page.locator("tbody tr").first()).toBeVisible();
    await expectNoSeriousViolations(page);
    await page.goto("/customers/CUST-SAM-003");
    if (theme === "dark") await page.evaluate(() => document.documentElement.classList.add("dark"));
    await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
    await expectNoSeriousViolations(page);
  });
}

