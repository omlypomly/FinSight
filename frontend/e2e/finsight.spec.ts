import { expect, test } from "@playwright/test";

test.describe("FinSight end to end", () => {
  test("overview shows the dataset and the live model", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
    await expect(page.getByText("Transactions").first()).toBeVisible();
    await expect(page.getByRole("status", { name: "Model status" })).toContainText("Model live");
  });

  test("explorer search narrows the table and keeps filters in the URL", async ({ page }) => {
    await page.goto("/#/transactions");
    const first = page.locator(".txn-table tbody tr").first();
    await expect(first).toBeVisible();
    const merchant = (await first.locator(".col-merchant").first().innerText()).trim();
    await page.getByRole("searchbox").fill(merchant);
    await expect(page).toHaveURL(new RegExp(`q=${encodeURIComponent(merchant).replace(/%20/g, "(\\+|%20)")}`));
    const rows = page.locator(".txn-table tbody tr .col-merchant");
    await expect(rows.first()).toHaveText(merchant);
  });

  test("an analyst can confirm an alert and undo it", async ({ page }) => {
    await page.goto("/#/alerts");
    const openTab = page.getByRole("tab", { name: /Open/ });
    await expect(page.locator(".alerts-table tbody tr").first()).toBeVisible();
    const before = Number((await openTab.locator(".seg-count").innerText()).replace(/,/g, ""));
    const row = page.locator(".alerts-table tbody tr").first();
    const merchant = (await row.locator(".col-merchant").innerText()).trim();
    await row.getByRole("button", { name: /as fraud/ }).click();
    await expect(openTab.locator(".seg-count")).toHaveText(String(before - 1).replace(/\B(?=(\d{3})+(?!\d))/g, ","));

    await page.getByRole("tab", { name: /Reviewed/ }).click();
    // Reviewed alerts are listed latest verdict first.
    const mine = page.locator(".alerts-table tbody tr").first();
    await expect(mine).toContainText(merchant);
    await expect(mine).toContainText("analyst");
    await expect(mine.locator(".verdict-tag")).toHaveText("Fraud");
    await mine.getByRole("button", { name: "Undo" }).click();
    await page.getByRole("tab", { name: /Open/ }).click();
    await expect(openTab.locator(".seg-count")).toHaveText(String(before).replace(/\B(?=(\d{3})+(?!\d))/g, ","));
  });

  test("reports show verdict statistics and a downloadable briefing", async ({ page, request }) => {
    await page.goto("/#/reports");
    await expect(page.getByText("Confirmed precision").first()).toBeVisible();
    await expect(page.getByRole("heading", { name: "How much fraud gets through?" })).toBeVisible();
    const href = await page.getByRole("link", { name: "Download .md" }).getAttribute("href");
    const res = await request.get(href!);
    expect(res.ok()).toBeTruthy();
    expect(await res.text()).toContain("# FinSight weekly fraud briefing");
  });

  test("threshold tool recomputes the trade-off", async ({ page }) => {
    await page.goto("/#/lab");
    await page.getByRole("tab", { name: "Threshold" }).click();
    const choice = page.locator("tr", { hasText: "Your choice" });
    await expect(choice).toBeVisible();
    const before = await choice.innerText();
    await page.getByRole("slider", { name: "Alerts per day" }).fill("30");
    await expect(choice).not.toHaveText(before);
  });

  test("monitoring and feedback tabs show their reports", async ({ page }) => {
    await page.goto("/#/lab");
    await page.getByRole("tab", { name: "Monitoring" }).click();
    await expect(page.getByRole("heading", { name: "Drift by month" })).toBeVisible();
    await expect(page.getByText("Pipeline bug: amounts sent in cents")).toBeVisible();
    await page.getByRole("tab", { name: "Feedback" }).click();
    await expect(page.getByRole("heading", { name: "Learning from analyst verdicts" })).toBeVisible();
  });

  test("a payment can be scored live with reasons", async ({ page }) => {
    await page.goto("/#/lab");
    await page.getByRole("tab", { name: "Live scoring" }).click();
    await expect(page.getByLabel("Customer")).not.toHaveValue("");
    await page.getByRole("button", { name: /40× the amount/ }).click();
    await page.getByRole("button", { name: "Score payment" }).click();
    await expect(page.locator(".score-big")).toHaveText(/^0\.\d{3}$/);
    await expect(page.getByText("Why this score")).toBeVisible();
  });
});
