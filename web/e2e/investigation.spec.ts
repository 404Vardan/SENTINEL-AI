import { expect, test, type Page } from "@playwright/test";

/** Collect uncaught errors and CSP violations (Chromium reports them on the console). */
function watch(page: Page) {
  const problems: string[] = [];
  page.on("pageerror", (e) => problems.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error" && /Content Security Policy|Refused to/i.test(m.text())) problems.push(m.text());
  });
  return problems;
}

test("investigation workspace: suspects, caveat, graph, timeline and comparison", async ({ page }) => {
  const problems = watch(page);
  await page.goto("/dashboard");
  await page.getByTestId("sample-db_pool_exhaustion").click();
  await page.getByTestId("tab-investigation").click();
  const inv = page.getByTestId("investigation");
  await expect(inv).toBeVisible();
  await expect(page.getByTestId("causal-caveat")).toContainText("not proven causation");
  await expect(page.getByTestId("suspect-1")).toBeVisible();
  // statistics never claim "confirmed": the top suspect is probable or a hypothesis
  await expect(page.getByTestId("suspect-1")).toContainText(/Probable|Hypothesis/);
  await expect(page.getByTestId("dependency-graph").locator("[data-rank='1']")).toHaveCount(1);
  await expect(page.getByTestId("anomaly-timeline").getByRole("button").first()).toBeVisible();
  await expect(page.getByTestId("comparison").locator("tbody tr").first()).toBeVisible();
  // a suspect's evidence opens the evidence drawer with the real log line
  await page.getByTestId("suspect-1").getByRole("button").first().click();
  await expect(page.getByTestId("evidence-drawer")).toBeVisible();
  await page.keyboard.press("Escape");
  expect(problems).toEqual([]);
});

test("incident memory: feedback is recorded and shown on a similar incident", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByTestId("sample-db_pool_exhaustion").click();
  await page.getByTestId("tab-memory").click();
  await expect(page.getByTestId("similar-incidents")).toBeVisible();
  await expect(page.getByTestId("feedback-state")).toContainText(/Unverified|engineer/);
  await page.getByTestId("verdict-confirmed").click();
  await page.getByTestId("feedback-resolution").fill("Raised the Hikari pool size and fixed the leaking query");
  await page.getByTestId("feedback-submit").click();
  await expect(page.getByTestId("feedback-state")).toContainText("Confirmed by engineer");

  // the second pool-exhaustion incident finds the first one, with the human-confirmed resolution
  await page.getByTestId("new-investigation").click();
  await page.getByTestId("sample-injection_attack").click();
  await expect(page.getByTestId("incident-title")).toContainText("connection pool exhaustion");
  await page.getByTestId("tab-memory").click();
  const item = page.getByTestId("similar-item").first();
  await expect(item).toContainText("Confirmed by engineer");
  await expect(item.getByTestId("similar-resolution")).toContainText("Raised the Hikari pool size");
});

test("feedback validation: 'different cause' needs a service", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByTestId("sample-oom_crashloop").click();
  await page.getByTestId("tab-memory").click();
  await page.getByTestId("verdict-different_cause").click();
  await expect(page.getByTestId("feedback-submit")).toBeDisabled();
  await page.getByTestId("feedback-cause").fill("node-pool-2");
  await page.getByTestId("feedback-submit").click();
  await expect(page.getByTestId("feedback-state")).toContainText("node-pool-2");
});
