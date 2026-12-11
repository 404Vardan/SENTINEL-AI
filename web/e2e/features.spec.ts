import { readFileSync } from "node:fs";

import { expect, test, type Page } from "@playwright/test";

function watchErrors(page: Page) {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error" && /Content Security Policy|Refused to/i.test(m.text())) errors.push(m.text());
  });
  return errors;
}

test("scanner flags injection, redacts secrets and rates commands", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/scanner");
  await page.getByTestId("scan-example").click();
  await page.getByTestId("scan-run").click();
  await expect(page.getByTestId("scan-injections")).toHaveText("2");
  await expect(page.getByTestId("scan-redactions")).toHaveText("2");
  const redacted = page.getByTestId("scan-redacted");
  await expect(redacted).toContainText("[REDACTED:url_credentials]");
  await expect(redacted).not.toContainText("example-pass");
  await expect(page.getByTestId("scan-injection-line").first()).toContainText("ignore_instructions");
  const risks = await page.getByTestId("scan-command").allInnerTexts();
  expect(risks.map((r) => r.toLowerCase())).toEqual([
    expect.stringContaining("low"),
    expect.stringContaining("medium"),
    expect.stringContaining("high"),
  ]);
  expect(errors).toEqual([]);
});

test("scanner rejects oversized input through the proxy", async ({ request }) => {
  const res = await request.post("/api/v1/scan", { data: { text: "x".repeat(20_001) } });
  expect(res.status()).toBe(422);
});

test("samples gallery shows benchmark results and runs a sample", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/samples");
  const card = page.getByTestId("sample-card-oom_crashloop");
  await expect(card).toContainText("OOMKilled");
  await expect(card.getByTestId("sample-bench")).toContainText("recommendation");
  await page.getByTestId("sample-run-oom_crashloop").click();
  await expect(page).toHaveURL(/\/dashboard\?sample=oom_crashloop/);
  await expect(page.getByTestId("incident-title")).toBeVisible();
  expect(errors).toEqual([]);
});

test("compare two reports side by side", async ({ page }) => {
  const errors = watchErrors(page);
  const ids: string[] = [];
  for (const s of ["db_pool_exhaustion", "injection_attack"]) {
    const res = await page.request.post(`/api/v1/samples/${s}/triage?mode=offline`);
    expect(res.ok()).toBeTruthy();
    ids.push((await res.json()).report_id);
  }
  await page.goto(`/compare?a=${ids[0]}&b=${ids[1]}`);
  await expect(page.getByTestId("compare-side-a")).toContainText("connection pool");
  await expect(page.getByTestId("compare-side-b")).toContainText("connection pool");
  await expect(page.getByTestId("compare-same-category")).toHaveText("yes");
  await expect(page.getByTestId("compare-similarity")).toHaveText(/\d+%/);
  // pickers list this session's reports and changing one updates the URL
  await page.getByTestId("compare-pick-b").selectOption("");
  await expect(page).toHaveURL(new RegExp(`/compare\\?a=${ids[0]}$`));
  expect(errors).toEqual([]);
});

test("report exports Markdown with verbatim commands", async ({ page }) => {
  await page.goto("/dashboard");
  await page.getByTestId("sample-db_pool_exhaustion").click();
  await expect(page.getByTestId("incident-title")).toBeVisible();
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("export-markdown").click()]);
  expect(dl.suggestedFilename()).toMatch(/^incident-[0-9a-f]{32}\.md$/);
  const md = readFileSync((await dl.path())!, "utf8");
  expect(md).toMatch(/^# .+/);
  expect(md).toContain("## Remediation checklist");
  await page.getByTestId("tab-remediation").click();
  const firstCommand = (await page.getByTestId("command").first().textContent())?.trim() ?? "";
  expect(firstCommand.length).toBeGreaterThan(0);
  expect(md).toContain(firstCommand.split("\n")[0]);
});

test("API reference lists the endpoints", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/api-reference");
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("API reference");
  await expect(page.getByText("/api/v1/scan", { exact: true })).toBeVisible();
  await expect(page.getByTestId("api-endpoints").locator("li")).toHaveCount(17);
  expect(errors).toEqual([]);
});

test("console: upload shows file chips, report opens on a clean overview with tabs", async ({ page }) => {
  const errors = watchErrors(page);
  await page.goto("/dashboard");
  const log = ["2030-01-01T10:00:00Z INFO api request ok", "2030-01-01T10:00:01Z INFO api request ok"].join("\n");
  await page.getByTestId("log-input").setInputFiles([
    { name: "a.log", mimeType: "text/plain", buffer: Buffer.from(log) },
    { name: "notes.md", mimeType: "text/markdown", buffer: Buffer.from("# Notes\n\n## Fix\n\nrestart\n") },
  ]);
  const chips = page.getByTestId("file-chips");
  await expect(chips).toContainText("a.log");
  await expect(chips).toContainText("notes.md"); // Markdown is routed to runbooks
  await expect(page.getByTestId("analyse")).toContainText("1 file");
  await page.getByRole("button", { name: "Remove a.log" }).click();
  await expect(page.getByTestId("analyse")).toBeDisabled();

  await page.getByTestId("sample-db_pool_exhaustion").click();
  await expect(page.getByTestId("panel-overview")).toBeVisible();
  await expect(page.getByTestId("first-steps").locator("li")).toHaveCount(3);
  // the long sections are behind tabs, not stacked on the page
  await expect(page.getByTestId("investigation")).toHaveCount(0);
  await page.getByTestId("tab-investigation").click();
  await expect(page.getByTestId("investigation")).toBeVisible();
  await expect(page.getByTestId("panel-overview")).toHaveCount(0);
  await page.getByTestId("new-investigation").click();
  await expect(page.getByTestId("sample-db_pool_exhaustion")).toBeVisible();
  expect(errors).toEqual([]);
});
