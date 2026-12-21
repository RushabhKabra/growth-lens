import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const SHOTS = path.join(__dirname, "..", "..", "docs", "screenshots");
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });

const PAGES: [string, string, RegExp][] = [
  ["/", "overview", /This week's story/],
  ["/hub", "data-hub", /Load and map files/],
  ["/quality", "quality", /Why don't the numbers agree/],
  ["/sales", "sales", /How are we selling/],
  ["/share", "share", /Who is taking our share/],
  ["/pricing", "pricing", /Did the price increase hurt/],
  ["/promotions", "promotions", /Which promotions pay back/],
  ["/panel", "panel", /Who buys, and who switched/],
  ["/opportunities", "opportunities", /Where can we grow/],
  ["/reports", "weekly-report", /Monday report/],
  ["/ask", "ask", /Ask a question, see the SQL/],
  ["/exports", "powerbi-export", /Export to Power BI/],
  ["/trade-spend", "trade-spend", /What is trade spend buying/],
  ["/premium", "premium", /Where do we grow/],
  ["/talking-points", "talking-points", /What do I say to each retailer/],
  ["/calendar", "calendar", /When do holidays and weather move sales/],
  ["/planner", "planner", /What should we promote next year/],
];

for (const [url, name, heading] of PAGES) {
  test(`${name}: loads, labelled synthetic, no errors`, async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.goto(url);
    await expect(page.getByRole("heading", { level: 1 })).toHaveText(heading);
    await expect(page.getByTestId("synthetic-banner")).toContainText("Synthetic demo data");
    await page.waitForLoadState("networkidle");
    await expect(page.getByText("Could not load")).toHaveCount(0);
    await shot(page, name);
    expect(errors).toEqual([]);
  });
}

test("overview tells one story and names what not to quote", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("kpi-sales")).toContainText("$");
  await expect(page.getByText(/pts: the share is moving here/)).toBeVisible();
  await expect(page.getByTestId("demo-path")).toContainText("Across all our items and markets in the latest 52 weeks");
  await expect(page.getByTestId("do-not-quote")).toContainText("Lakeshore Foods - Quebec POS");
});

test("promotions page labels its scope", async ({ page }) => {
  await page.goto("/promotions");
  await expect(page.getByTestId("promo-scope")).toContainText("Hamburger Buns, Northway Grocers - Ontario");
});

test("quality page lists the planted problems", async ({ page }) => {
  await page.goto("/quality");
  const log = page.getByTestId("issue-table");
  for (const check of ["duplicates", "missing_week", "pos_vs_shipments", "units_vs_cases", "outlier", "upc_format", "sku_unmatched"]) {
    await expect(log.getByText(check, { exact: true }).first()).toBeVisible();
  }
  await expect(page.getByTestId("methods-note")).toContainText("Cleaning rules");
});

test("pricing shows an elasticity with a confidence interval", async ({ page }) => {
  await page.goto("/pricing");
  await expect(page.getByTestId("elasticity")).toContainText("95% CI");
  await expect(page.getByTestId("price-margin")).toContainText("Our margin per week");
});

test("ask in plain English shows SQL and a result", async ({ page }) => {
  await page.goto("/ask");
  await page.getByTestId("ask-input").fill("share by brand in Quebec last 13 weeks");
  await page.getByTestId("ask-submit").click();
  await expect(page.getByTestId("ask-sql")).toHaveValue(/SELECT brand/);
  await expect(page.getByTestId("ask-result").locator("tbody tr")).toHaveCount(5);
  await shot(page, "ask-answered");
});

test("weekly report builds PDF and Excel", async ({ page }) => {
  await page.goto("/reports");
  await page.getByTestId("report-run").click();
  await expect(page.getByTestId("report-headlines").locator("li").first()).toBeVisible({ timeout: 30_000 });
  await expect(page.getByRole("link", { name: "Download PDF" })).toBeVisible();
});

test("data hub auto-maps a resent POS file in a new layout", async ({ page }) => {
  await page.goto("/hub");
  const sample = path.join(__dirname, "..", "..", "data", "samples", "lakeshore_on_resend_2025-12-27.csv");
  await page.getByTestId("hub-file").setInputFiles(sample);
  await expect(page.getByTestId("hub-type")).toHaveText("pos");
  await shot(page, "data-hub-mapping");
  // Loading it is covered by `make demo-upload`, so the e2e run leaves the demo data unchanged.
});


test("what-if funding changes the trade-spend answer", async ({ page }) => {
  await page.goto("/trade-spend");
  const net = page.getByTestId("ts-net");
  await expect(net).toContainText("spend exceeded");
  await page.getByTestId("a-trade_funded_pct").fill("15");
  await page.getByRole("button", { name: "Recalculate" }).click();
  await expect(net).not.toContainText("spend exceeded");
  await expect(page.getByText("What-if: not the defaults")).toBeVisible();
  await page.getByRole("button", { name: "Back to defaults" }).click();
  await expect(net).toContainText("spend exceeded");
});

test("overview shows the growth step and listing tile", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("demo-path")).toContainText("Premium is the bright spot");
  await expect(page.getByTestId("kpi-listing")).toContainText("$");
});

test("talking points read as sentences", async ({ page }) => {
  await page.goto("/talking-points");
  await expect(page.getByTestId("talking-points")).toContainText("our dollar share");
});


test("planning calendar covers 2027 and later, with weather drivers", async ({ page }) => {
  await page.goto("/calendar");
  const cal = page.getByTestId("planning-calendar");
  await expect(cal).toContainText("Victoria Day");
  await expect(cal).toContainText("2027-05-22");
  await page.getByLabel("Year").selectOption("2031");
  await expect(cal).toContainText("2031-");
  await page.getByLabel("Region").selectOption("Quebec");
  await expect(cal).toContainText("Saint Jean Baptiste Day");
  await expect(page.getByTestId("weather-effect")).toContainText("per °C");
});

test("promo baseline can be switched to plain for comparison", async ({ page }) => {
  await page.goto("/promotions");
  await expect(page.getByTestId("promo-scope")).toContainText("Baseline: seasonal");
  await page.getByTestId("seasonal-toggle").uncheck();
  await expect(page.getByTestId("promo-scope")).toContainText("Baseline: plain");
});


test("planner shows a both-sides plan and what each line needs", async ({ page }) => {
  test.setTimeout(90_000);
  await page.goto("/planner");
  await expect(page.getByTestId("plan-this-year")).toContainText("lost value", { timeout: 60_000 });
  // a plan, or (once real promotion data is fitted and lift fades) none that leaves both sides ahead
  await expect(page.getByTestId("plan-table").or(page.getByTestId("plan-empty"))).toBeVisible();
  if (await page.getByTestId("plan-table").isVisible()) await expect(page.getByTestId("plan-table")).toContainText("Sourdough");
  await expect(page.getByTestId("plan-levers")).toContainText("White Loaf");
});

test("promotions show where the extra units came from and the retailer's side", async ({ page }) => {
  await page.goto("/promotions");
  await expect(page.getByTestId("kpi-switching")).toContainText("from our other items", { timeout: 30_000 });
  await expect(page.getByTestId("kpi-retailer")).toContainText("funding share where both sides gain");
});
