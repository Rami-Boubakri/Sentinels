import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "Sentinels!Demo2026";
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function login(page: Page, user: string, password = PASSWORD) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(password);
  await page.getByRole("button", { name: "Sign in" }).click();
}

test("login sets an httpOnly refresh cookie that scripts cannot read", async ({ page, context }) => {
  await login(page, "operator");
  await page.waitForURL(/dashboard/);
  const cookie = (await context.cookies()).find((c) => c.name === "sentinels_refresh");
  expect(cookie).toBeDefined();
  expect(cookie?.httpOnly).toBe(true);
  expect(cookie?.sameSite).toBe("Lax");
  expect(cookie?.path).toBe("/api/v1/auth");
  expect(await page.evaluate(() => document.cookie)).not.toContain("sentinels_refresh");
});

test("session is restored from the refresh cookie after the access token is lost", async ({ page }) => {
  await login(page, "operator");
  await page.waitForURL(/dashboard/);
  await page.evaluate(() => window.sessionStorage.clear());
  const refreshed = page.waitForResponse((r) => r.url().includes("/auth/refresh") && r.request().method() === "POST");
  await page.goto("/tickets");
  expect((await refreshed).status()).toBe(200);
  await expect(page).toHaveURL(/tickets/);
  await expect(page.locator("tbody tr").first()).toBeVisible();
});

test("an expired access token is refreshed silently on 401", async ({ page }) => {
  await login(page, "admin");
  await page.waitForURL(/dashboard/);
  await page.evaluate(() => {
    const s = JSON.parse(window.sessionStorage.getItem("sentinels.session") ?? "{}");
    s.token = s.token.slice(0, -4) + "AAAA"; // tampered signature -> 401 from the API
    window.sessionStorage.setItem("sentinels.session", JSON.stringify(s));
  });
  const refreshed = page.waitForResponse((r) => r.url().includes("/auth/refresh"));
  await page.goto("/audit");
  expect((await refreshed).status()).toBe(200);
  await expect(page).toHaveURL(/audit/);
  await expect(page.getByRole("button", { name: /Verify chain/ })).toBeVisible();
});

test("sign out revokes the refresh token server-side", async ({ page, context }) => {
  await login(page, "auditor");
  await page.waitForURL(/dashboard/);
  const before = (await context.cookies()).find((c) => c.name === "sentinels_refresh")?.value;
  expect(before).toBeTruthy();
  const loggedOut = page.waitForResponse((r) => r.url().includes("/auth/logout"));
  await page.getByRole("button", { name: "Sign out" }).click();
  expect((await loggedOut).status()).toBe(200);
  await page.waitForURL(/login/);
  expect((await context.cookies()).find((c) => c.name === "sentinels_refresh")).toBeUndefined();
  const replay = await page.request.post(`${API}/api/v1/auth/refresh`, { data: { refresh_token: before } });
  expect(replay.status()).toBe(401);
  await page.goto("/dashboard");
  await page.waitForURL(/login/);
});

test("locked account shows a clear lockout message", async ({ page }) => {
  const user = "garanties";
  for (let i = 0; i < 5; i++) {
    const r = await page.request.post(`${API}/api/v1/auth/login`, { data: { username: user, password: "wrong-password" } });
    expect([401, 423]).toContain(r.status());
  }
  await login(page, user);
  const alert = page.getByRole("alert").filter({ hasText: /locked/i });
  await expect(alert).toContainText(/temporarily locked/i);
  await expect(page).toHaveURL(/login/);
  const results = await new AxeBuilder({ page }).withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  expect(results.violations.filter((v) => v.impact === "serious" || v.impact === "critical")).toEqual([]);
});
