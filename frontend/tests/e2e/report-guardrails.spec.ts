import AxeBuilder from "@axe-core/playwright";
import { expect, test, type APIRequestContext, type Page } from "@playwright/test";

const PASSWORD = process.env.DEMO_PASSWORD ?? "Sentinels!Demo2026";
const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";
const GFE_EVENT = "Rating downgraded from BB to B- after Q3; DSCR fell below the 1.1 covenant; exposure is large.";

async function login(page: Page, user: string) {
  await page.goto("/login");
  await page.getByLabel("Username").fill(user);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL(/dashboard|departments|tickets/);
}

async function token(request: APIRequestContext, user: string): Promise<string> {
  const r = await request.post(`${API}/api/v1/auth/token`, { form: { username: user, password: PASSWORD } });
  expect(r.status(), `login as ${user}`).toBe(200);
  return (await r.json()).access_token as string;
}

/** Submits the CUST-GFE-006 early-warning event and returns the ticket id and the GGEI report id. */
async function gfeTicket(request: APIRequestContext): Promise<{ ticketId: number; reportId: number }> {
  const op = await token(request, "operator");
  const created = await request.post(`${API}/api/v1/events`, {
    headers: { Authorization: `Bearer ${op}` },
    data: { source: "demo", customer_id: "CUST-GFE-006", event_type: "early_warning", details: GFE_EVENT },
  });
  expect(created.status()).toBe(202);
  const ticketId = (await created.json()).ticket_id as number;
  const admin = await token(request, "admin");
  for (let i = 0; i < 40; i++) {
    const t = await (await request.get(`${API}/api/v1/tickets/${ticketId}`, { headers: { Authorization: `Bearer ${admin}` } })).json();
    const ggei = (t.reports as { id: number; department_id: string; status: string }[]).find((r) => r.department_id === "DIR_GGEI");
    if (ggei && ggei.status === "pending_review") return { ticketId, reportId: ggei.id };
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
  throw new Error("GGEI report did not reach pending_review");
}

async function seriousViolations(page: Page): Promise<string[]> {
  const results = await new AxeBuilder({ page }).include("dialog[open]").withTags(["wcag2a", "wcag2aa", "wcag21aa", "wcag22aa"]).analyze();
  return results.violations.filter((v) => v.impact === "serious" || v.impact === "critical").map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(" ")).join(", ")}`);
}

test("ggei edits a restructuring offer to an 18-month moratorium and execution is blocked", async ({ page, request }) => {
  const { ticketId } = await gfeTicket(request);
  await login(page, "ggei");
  await page.goto(`/tickets/${ticketId}`);
  const card = page.locator("article").filter({ has: page.getByRole("heading", { name: "Corporate Credit (GGEI)" }) });
  await card.getByRole("button", { name: "Modify" }).click();

  const dialog = page.getByRole("dialog", { name: "Modify report" });
  await expect(dialog).toBeVisible();
  await dialog.getByLabel("Action type").selectOption({ label: "Restructuring offer" });
  await expect(dialog.getByRole("group", { name: "Action parameters" })).toBeVisible();
  await dialog.getByLabel("Moratorium (months)").fill("18");
  await dialog.getByLabel("Confidence (%)").fill("90");
  expect(await seriousViolations(page)).toEqual([]);
  await dialog.getByRole("button", { name: "Save changes" }).click();

  await expect(card.getByText("Human edited")).toBeVisible();
  await expect(card.getByText(/^v2 ·/)).toBeVisible();
  await expect(card.getByText("Moratorium (months): 18")).toBeVisible();
  await expect(card.getByText("Restructuring offer", { exact: false }).first()).toBeVisible();

  await card.getByRole("button", { name: "Approve & execute" }).click();
  const confirm = page.getByRole("dialog", { name: "Approve and execute?" });
  await confirm.getByRole("button", { name: "Approve & execute" }).click();

  await expect(card.getByText(/^Blocked by guardrails/)).toBeVisible();
  await expect(card.getByText("moratorium longer than 12 months requires committee approval")).toBeVisible();
  await expect(card.getByText("Approved by ggei")).toBeVisible();
});

test("modify dialog validates structured parameters before saving", async ({ page, request }) => {
  const { ticketId } = await gfeTicket(request);
  await login(page, "ggei");
  await page.goto(`/tickets/${ticketId}`);
  const card = page.locator("article").filter({ has: page.getByRole("heading", { name: "Corporate Credit (GGEI)" }) });
  await card.getByRole("button", { name: "Modify" }).click();
  const dialog = page.getByRole("dialog", { name: "Modify report" });
  await dialog.getByLabel("Action type").selectOption({ label: "Restructuring offer" });
  await dialog.getByLabel("Moratorium (months)").fill("48");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog.getByRole("alert")).toHaveText("Moratorium (months) must be between 0 and 36.");
  await expect(dialog).toBeVisible();

  await dialog.getByLabel("Action type").selectOption({ label: "Adjust credit limit" });
  await expect(dialog.getByLabel("Credit limit change (%)")).toBeVisible();
  await expect(dialog.getByLabel("Moratorium (months)")).toHaveCount(0);
  await dialog.getByLabel("Credit limit change (%)").fill("");
  await dialog.getByRole("button", { name: "Save changes" }).click();
  await expect(dialog.getByRole("alert")).toHaveText("Credit limit change (%) is required for this action type.");
  await dialog.getByRole("button", { name: "Cancel" }).click();
  await expect(dialog).toBeHidden();
});

test("garanties (French spelling) signs in and lands on the collateral department", async ({ page, request }) => {
  // The lockout test deliberately locks this account; an admin unlocks it first so the check is order-independent.
  const admin = await token(request, "admin");
  const headers = { Authorization: `Bearer ${admin}` };
  const users = (await (await request.get(`${API}/api/v1/users`, { headers })).json()) as { id: number; username: string }[];
  const target = users.find((u) => u.username === "garanties");
  expect(target, "seeded user garanties").toBeDefined();
  expect((await request.patch(`${API}/api/v1/users/${target!.id}`, { headers, data: { unlock: true } })).status()).toBe(200);
  await login(page, "garanties");
  await expect(page).toHaveURL(/\/departments\/DIR_GARANTIES$/);
  await expect(page.getByRole("heading", { name: "Collateral Monitoring" })).toBeVisible();
});
