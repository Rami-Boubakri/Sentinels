import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "Sentinels!Demo2026";
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/dashboard|departments|tickets/);
}

async function expectNoViolations(page: Page) {
  await page.waitForLoadState("load");
  await expect(page.locator("main h1, main h2").first()).toBeVisible();
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  for (const v of results.violations) for (const n of v.nodes.slice(0, 3)) console.log(v.id, v.impact, n.target.join(" "));
  expect(results.violations.map((v) => v.id + ": " + v.nodes.length)).toEqual([]);
}

async function horizontalOverflow(page: Page) {
  return page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
}

async function setTheme(page: Page, theme: "light" | "dark") {
  await page.evaluate((t) => {
    localStorage.setItem("theme", t);
    document.documentElement.classList.toggle("dark", t === "dark");
  }, theme);
  // Let colour transitions finish before measuring contrast.
  await page.waitForTimeout(400);
}

test("anonymous /login makes no refresh request and logs no console errors", async ({ page }) => {
  const errors: string[] = [];
  const refreshes: string[] = [];
  page.on("console", (m) => { if (m.type() === "error") errors.push(m.text()); });
  page.on("response", (r) => { if (r.url().includes("/auth/refresh")) refreshes.push(String(r.status())); });
  await page.goto("/login");
  await expect(page.getByRole("button", { name: "Sign in" })).toBeVisible();
  await page.waitForTimeout(800);
  expect(refreshes).toEqual([]);
  expect(errors).toEqual([]);
  await expectNoViolations(page);
});

test("admin manages users: create, lock, unlock, disable, reset password, edit role", async ({ page, request }) => {
  const uname = "e2e.user" + Date.now().toString().slice(-6);
  await login(page, "admin");
  const nav = page.getByRole("navigation", { name: "Main" });
  await nav.getByRole("link", { name: "Users" }).click();
  await page.waitForURL(/\/admin\/users$/);
  await expect(page.getByRole("heading", { level: 1, name: "User management" })).toBeVisible();
  await expect(page.locator("tbody tr").first()).toBeVisible();
  await expectNoViolations(page);

  await page.getByRole("button", { name: "Create user" }).click();
  const dlg = page.getByRole("dialog", { name: "Create user" });
  await expect(dlg).toBeVisible();
  await expectNoViolations(page);
  await dlg.getByLabel("Username").fill(uname);
  await dlg.getByLabel("Full name").fill("E2E Analyst");
  await dlg.getByLabel("Role").selectOption("department_worker");
  await dlg.getByLabel("Department").selectOption("DIR_ALM");
  await dlg.getByLabel("Initial password").fill("weak");
  await dlg.getByRole("button", { name: "Create user" }).click();
  await expect(dlg.getByRole("alert")).toContainText("at least 12 characters");
  await dlg.getByLabel("Initial password").fill("E2e-Strong-Pass1!");
  await dlg.getByRole("button", { name: "Create user" }).click();
  await expect(dlg).toBeHidden();
  const row = page.locator("tbody tr", { hasText: uname });
  await expect(row).toBeVisible();
  await expect(row.getByText("Active", { exact: true })).toBeVisible();

  // Lock the account with repeated failed sign-ins through the API.
  for (let i = 0; i < 6; i++) await request.post(API + "/api/v1/auth/token", { form: { username: uname, password: "wrong-password" } });
  await page.reload();
  await expect(row.getByText("Locked", { exact: true })).toBeVisible();
  await row.getByRole("button", { name: "Unlock " + uname }).click();
  await expect(row.getByText("Active", { exact: true })).toBeVisible();

  await row.getByRole("button", { name: "Disable " + uname }).click();
  await expect(row.getByText("Disabled", { exact: true })).toBeVisible();
  await row.getByRole("button", { name: "Enable " + uname }).click();
  await expect(row.getByText("Active", { exact: true })).toBeVisible();

  await row.getByRole("button", { name: "Reset password for " + uname }).click();
  const reset = page.getByRole("dialog", { name: "Reset password" });
  await reset.getByLabel("New password").fill("E2e-Rotated-Pass2!");
  await reset.getByRole("button", { name: "Reset password" }).click();
  await expect(reset).toBeHidden();
  const relogin = await request.post(API + "/api/v1/auth/token", { form: { username: uname, password: "E2e-Rotated-Pass2!" } });
  expect(relogin.status()).toBe(200);

  await row.getByRole("button", { name: "Edit role of " + uname }).click();
  const edit = page.getByRole("dialog", { name: "Edit role" });
  await edit.getByLabel("Role").selectOption("auditor");
  await edit.getByRole("button", { name: "Save changes" }).click();
  await expect(edit).toBeHidden();
  await expect(row.getByText("Auditor", { exact: true })).toBeVisible();

  // The signed-in admin cannot disable or demote their own account.
  const me = page.locator("tbody tr", { hasText: "(you)" });
  await expect(me.getByRole("button", { name: /^Disable/ })).toHaveCount(0);

  for (const theme of ["light", "dark"] as const) {
    await setTheme(page, theme);
    await expectNoViolations(page);
  }
  await page.setViewportSize({ width: 375, height: 812 });
  await expect(page.locator("tbody tr").first()).toBeVisible();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
  await expectNoViolations(page);
});

test("non-admin users do not see the Users navigation link", async ({ page }) => {
  await login(page, "operator");
  await expect(page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Users" })).toHaveCount(0);
  await page.goto("/admin/users");
  await expect(page.getByText("restricted to administrators")).toBeVisible();
});

test("SLA badges appear on dashboard, ticket list and ticket detail, with an SLA filter", async ({ page }) => {
  await login(page, "admin");
  const sla = page.getByRole("region", { name: "SLA compliance" });
  await expect(sla).toBeVisible();
  for (const label of ["On track", "At risk", "Breached", "Met"]) await expect(sla.getByText("SLA: " + label, { exact: true })).toBeVisible();
  await expectNoViolations(page);

  await page.getByRole("navigation", { name: "Main" }).getByRole("link", { name: "Tickets" }).click();
  await page.waitForURL(/\/tickets$/);
  await expect(page.locator("tbody tr").first()).toBeVisible();
  await expect(page.locator("tbody tr").first().getByText(/SLA: /)).toBeVisible();
  await expectNoViolations(page);

  const filter = page.getByLabel("SLA status");
  for (const [value, label] of [["breached", "Breached"], ["met", "Met"], ["on_track", "On track"], ["at_risk", "At risk"]] as const) {
    await Promise.all([
      page.waitForResponse((r) => r.url().includes("/api/v1/tickets") && r.url().includes("sla_status=" + value) && r.ok()),
      filter.selectOption(value),
    ]);
    await expect(page.getByRole("heading", { level: 1, name: "Tickets" })).toBeVisible();
    const empty = page.getByText("No tickets found");
    const badges = page.locator("tbody tr span:not(.sr-only)").filter({ hasText: /^SLA: / });
    await expect(badges.first().or(empty)).toBeVisible();
    const texts = await badges.allTextContents();
    if (texts.length === 0) await expect(empty).toBeVisible();
    for (const t of texts) expect(t).toMatch(new RegExp("^SLA: " + label));
  }
  await Promise.all([
    page.waitForResponse((r) => r.url().includes("/api/v1/tickets") && !r.url().includes("sla_status=") && r.ok()),
    filter.selectOption(""),
  ]);

  await page.locator("tbody tr").first().getByRole("link").first().click();
  await page.waitForURL(/\/tickets\/\d+$/);
  await expect(page.getByText(/SLA: /).first()).toBeVisible();
  await expectNoViolations(page);

  for (const theme of ["dark", "light"] as const) {
    await setTheme(page, theme);
    await expectNoViolations(page);
  }
  await page.goto("/tickets?sla=on_track");
  await expect(page.getByLabel("SLA status")).toHaveValue("on_track");
  await page.setViewportSize({ width: 375, height: 812 });
  await expect(page.locator("tbody tr").first()).toBeVisible();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
  await expectNoViolations(page);
  await page.goto("/dashboard");
  await expect(page.getByRole("region", { name: "SLA compliance" })).toBeVisible();
  expect(await horizontalOverflow(page)).toBeLessThanOrEqual(0);
  await expectNoViolations(page);
});
