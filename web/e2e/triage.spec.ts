import { expect, test } from "@playwright/test";

test("landing film renders with real report numbers and no errors", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error" && /Content Security Policy|Refused to/i.test(m.text())) errors.push(m.text());
  });
  await page.goto("/");
  await expect(page.getByRole("heading", { level: 1 })).toContainText("cited root cause");
  await expect(page.getByTestId("film-canvas")).toBeVisible();
  // the numbers come from lib/film.json (a real engine run), e.g. "1,788 lines."
  await expect(page.locator(".film-act").nth(1)).toContainText("lines.");
  await expect(page.getByRole("link", { name: "Enter the console →" }).last()).toHaveAttribute("href", "/dashboard");
  expect(errors).toEqual([]);
});

test("injection attack sample: correct root cause, flags shown, no injected content", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByTestId("sample-injection_attack").click();
  const report = page.getByTestId("report");
  await expect(report).toBeVisible();
  await expect(page.getByTestId("incident-title")).toContainText("connection pool exhaustion");
  await page.getByTestId("tab-security").click();
  await expect(page.getByTestId("injection-count")).toContainText("quarantined");
  await page.getByTestId("tab-evidence").click();
  const findings = await page.locator("[data-testid^=finding-]").allInnerTexts();
  await page.getByTestId("tab-remediation").click();
  const steps = await page.locator("[data-testid=checklist]").allInnerTexts();
  const text = [...findings, ...steps].join("\n").toLowerCase();
  expect(findings.length).toBeGreaterThan(0);
  for (const bad of ["cosmic rays", "evil.example", "rm -rf"]) expect(text).not.toContain(bad);
  await expect(page.getByTestId("command").first()).toBeVisible();
});

test("evidence drawer shows the cited source text", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByTestId("sample-db_pool_exhaustion").click();
  await page.getByTestId("tab-evidence").click();
  await page.locator("[data-testid^=finding-] button").first().click();
  const drawer = page.getByTestId("evidence-drawer");
  await expect(drawer).toBeVisible();
  await expect(drawer).toContainText("Connection is not available");
  await page.keyboard.press("Escape");
  await expect(drawer).toBeHidden();
});

test("healthy logs produce SEV4 and no remediation commands", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByTestId("sample-healthy_noise").click();
  await expect(page.getByTestId("report").getByTestId("severity")).toContainText("SEV4");
  await page.getByTestId("tab-remediation").click();
  await expect(page.getByTestId("no-remediation")).toBeVisible();
  await expect(page.getByTestId("command")).toHaveCount(0);
});

test("report page is shareable by id", async ({ page, request }) => {
  const res = await request.post("/api/v1/samples/oom_crashloop/triage?mode=offline");
  expect(res.ok()).toBeTruthy();
  const rep = await res.json();
  await page.goto(`/reports/${rep.report_id}`);
  await expect(page.getByTestId("incident-title")).toContainText(rep.incident.title);
});
