import { expect, test, type Page } from "@playwright/test";
import path from "node:path";

const SHOTS = path.join(__dirname, "..", "..", "docs", "screenshots");
const shot = (page: Page, name: string) => page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });

const PAGES: [string, string, RegExp][] = [
  ["/", "overview", /^Home$/],
  ["/hub", "data-hub", /^Sources and mapping$/],
  ["/quality", "quality", /^Data health$/],
  ["/sales", "sales", /^Sales$/],
  ["/share", "share", /^Market share$/],
  ["/pricing", "pricing", /^Pricing$/],
  ["/promotions", "promotions", /^Promotion performance$/],
  ["/panel", "panel", /^Shoppers and switching$/],
  ["/opportunities", "opportunities", /^Distribution gaps$/],
  ["/reports", "weekly-report", /^Weekly report$/],
  ["/ask", "ask", /^Assistant$/],
  ["/exports", "powerbi-export", /^Power BI and exports$/],
  ["/trade-spend", "trade-spend", /^Trade spend$/],
  ["/premium", "premium", /^Premium$/],
  ["/talking-points", "talking-points", /^Retailer talking points$/],
  ["/calendar", "calendar", /^Holidays and weather$/],
  ["/planner", "planner", /^Promotion planner$/],
  ["/alerts", "kpi-alerts", /^Alerts$/],
  ["/forecast", "forecast", /^Forecast$/],
  ["/products", "product-tags", /^Products and tags$/],
  ["/availability", "availability", /^Availability$/],
  ["/stores", "stores", /^Stores$/],
  ["/assortment", "assortment", /^Assortment review$/],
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

test("home shows the headline numbers, retailers and what not to quote", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("kpi-sales")).toContainText("$");
  await expect(page.getByTestId("kpi-pl")).toContainText("taking share");
  await expect(page.getByTestId("retailer-table").locator("tbody tr")).toHaveCount(4);
  await expect(page.getByTestId("promo-card")).toContainText("needed");
  await expect(page.getByTestId("do-not-quote")).toContainText("Lakeshore Foods - Quebec POS");
  await expect(page.getByTestId("topbar-week")).toContainText("Data to week ending");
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

test("a question it can't answer offers ones it can, and choosing one answers it", async ({ page }) => {
  await page.goto("/ask");
  await page.getByTestId("ask-input").fill("profit = 0");
  await page.getByTestId("ask-submit").click();
  const offers = page.getByTestId("ask-offers").getByRole("button");
  await expect(offers.first()).toBeVisible();
  expect(await offers.count()).toBeGreaterThanOrEqual(3);
  await page.getByTestId("ask-offers").getByRole("button", { name: "did our promotions make money" }).click();
  await expect(page.getByTestId("ask-answer")).toContainText("trade spend");
  await expect(page.getByTestId("ask-offers")).toHaveCount(0);
  await expect(page.getByTestId("ask-sql")).toHaveCount(0);
  await page.getByTestId("ask-page").click();
  await expect(page).toHaveURL(/trade-spend/);
});

test("ask a follow-up that changes only what it mentions", async ({ page }) => {
  await page.goto("/ask");
  await page.getByTestId("ask-input").fill("share by brand in Quebec last 13 weeks");
  await page.getByTestId("ask-submit").click();
  await expect(page.getByTestId("ask-understood")).toContainText("dollar share by brand · Quebec · last 13 weeks");
  await page.getByTestId("ask-input").fill("now just Ontario");
  await page.getByTestId("ask-submit").click();
  await expect(page.getByTestId("ask-understood")).toContainText("dollar share by brand · Ontario · last 13 weeks");
  await page.getByTestId("ask-followups").getByRole("button", { name: "by retailer" }).click();
  await expect(page.getByTestId("ask-sql")).toHaveValue(/SELECT banner/);
  await expect(page.getByTestId("ask-thread").locator("li")).toHaveCount(3);
  await shot(page, "ask-follow-up");
  await page.getByTestId("ask-new").click();
  await expect(page.getByTestId("ask-thread")).toHaveCount(0);
});

test("forecast shows 13 weeks with ranges, a backtest and a breakdown", async ({ page }) => {
  await page.goto("/forecast");
  await expect(page.getByTestId("fc-total")).toContainText(/likely \$[\d.]+M to \$[\d.]+M/);
  await expect(page.getByTestId("fc-weeks").locator("tbody tr")).toHaveCount(13);
  await expect(page.getByTestId("fc-weeks")).toContainText("Christmas");
  await expect(page.getByTestId("fc-trust")).toContainText("same week last year");
  await page.getByLabel("Break down by").selectOption("Retailer");
  await expect(page.getByTestId("fc-series").locator("tbody tr")).toHaveCount(4);
  await page.getByTestId("fc-series").getByText("ValuMax").click();
  await expect(page.getByRole("heading", { name: /ValuMax: weekly sales and forecast/ })).toBeVisible();
  await page.goto("/");
  await expect(page.getByTestId("home-forecast")).toContainText("Next 13 weeks");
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
  await expect(page.getByTestId("hub-check")).toContainText("Nothing will be left out");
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

test("home shows premium growth and the listing tile", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("premium-line")).toContainText("Premium is growing");
  await expect(page.getByTestId("kpi-listing")).toContainText("$");
});

test("talking points read as sentences", async ({ page }) => {
  await page.goto("/talking-points");
  await expect(page.getByTestId("talking-points")).toContainText("our dollar share");
});

test("a product tag narrows the assortment review and the forecast", async ({ page }) => {
  await page.goto("/assortment");
  await page.getByLabel("Retailer").selectOption("ValuMax");
  await expect(page.getByTestId("asst-risk")).toContainText("5 of 10");
  await page.getByLabel("Product tag").selectOption("Breakfast");
  await expect(page.getByTestId("asst-risk")).toContainText("1 of 2");
  await expect(page.getByTestId("asst-ours")).toContainText("English Muffins");
  await expect(page.getByTestId("asst-ours")).not.toContainText("Sourdough");
  await page.goto("/trade-spend");
  await page.getByLabel("Product tag").selectOption("Barbecue season");
  await expect(page.getByTestId("ts-spend")).toContainText("142 events");
});

test("assortment review names what to defend and what to offer", async ({ page }) => {
  await page.goto("/assortment");
  await page.getByLabel("Retailer").selectOption("ValuMax");
  await expect(page.getByTestId("asst-risk")).toContainText("5 of 10");
  await expect(page.getByTestId("asst-lines")).toContainText("offer Maple Hearth English Muffins");
  await expect(page.getByTestId("asst-ours")).toContainText("Defend");
  await page.getByLabel("Retailer").selectOption("Cedar Market");
  await expect(page.getByTestId("asst-risk")).toContainText("1 of 10");
});

test("stores rank by size and a store explains itself", async ({ page }) => {
  await page.goto("/stores");
  await page.getByLabel("Retailer").selectOption("Northway Grocers");
  await page.getByLabel("Region").selectOption("West");
  await expect(page.getByTestId("store-table").locator("tbody tr")).toHaveCount(24);
  await page.getByRole("button", { name: "Open store NAB014" }).click();
  await expect(page.getByTestId("store-why")).toContainText("not on shelf here");
  await expect(page.getByTestId("store-items")).toContainText("listing gap");
  await page.goto("/availability");
  await page.getByTestId("oos-chronic").getByRole("link", { name: "NAB005" }).click();
  await expect(page.getByTestId("store-why")).toContainText("out-of-stock");
});

test("availability shows what is out now and repeat problems", async ({ page }) => {
  await page.goto("/availability");
  await expect(page.getByTestId("oos-coverage")).toContainText("ValuMax");
  await expect(page.getByTestId("oos-out-now")).toContainText("NON011");
  await expect(page.getByTestId("oos-chronic")).toContainText("NAB005");
  await expect(page.getByTestId("oos-events")).toContainText("still out");
  await page.getByLabel("Retailer").selectOption("Lakeshore Foods");
  await expect(page.getByText("Nothing is out in the latest week.")).toBeVisible();
  await page.goto("/alerts");
  await expect(page.locator("tr", { hasText: "Sales lost to empty shelves, by retailer" }).last()).toContainText("> $100");
  await expect(page.getByText(/lost to empty or near-empty shelves/)).toBeVisible();
});

test("a new product tag filters Sales and Market share", async ({ page }) => {
  const tag = "E2E tag";
  await page.request.post("/api/attributes/delete", { data: { name: tag } });   // left over from a failed run
  await page.goto("/products");
  await page.getByLabel("Name").fill(tag);
  await page.getByRole("button", { name: "Add tag" }).click();
  await expect(page.getByTestId("tag-list")).toContainText(tag);
  const box = page.getByLabel(`${tag}: Maple Hearth Plain Bagels 6 pk`);
  await box.click();                       // ticks once the server has saved it
  await expect(box).toBeChecked();
  await expect(page.getByTestId("tag-list").getByRole("row", { name: new RegExp(tag) })).toContainText("1");
  await page.goto("/sales");
  await page.getByLabel("Break down by").selectOption("Segment");
  await page.getByLabel("Product tag").selectOption(tag);
  await expect(page.getByTestId("sales-table").locator("tbody tr")).toHaveCount(1);
  await expect(page.getByTestId("sales-table")).toContainText("Bagels");
  await page.goto("/products");
  page.once("dialog", (d) => d.accept());
  await page.getByRole("button", { name: `Delete tag ${tag}` }).click();
  await expect(page.getByTestId("tag-list")).not.toContainText(tag);
});

test("the upload page says when no row can be used, and won't load the file", async ({ page }) => {
  await page.goto("/hub");
  await page.getByTestId("hub-file").setInputFiles({ name: "new-retailer.csv", mimeType: "text/csv", buffer: Buffer.from(
    "BANNER,STORE_NBR,PROVINCE,ITEM_UPC,WK_END_DT,POS_QTY,POS_AMT\nSOMEONE NEW,S1,ON,062345001074,2026-12-12,5,17.45\n") });
  await expect(page.getByTestId("hub-check")).toContainText("0 of 1 rows can be used");
  await expect(page.getByTestId("hub-check")).toContainText("SOMEONE NEW");
  await expect(page.getByTestId("hub-commit")).toBeDisabled();
});

const LOAD = { id: "l1", kind: "rebuild", who: "Priya", file: null, step: null, steps: ["Reading the files", "Checking the data"], seconds: 3,
  usual_seconds: 18, started_at: "2026-12-26T09:00:00", error: null, result: null };

test("data hub holds market data with dates that can't be right", async ({ page }) => {
  const file = (week: string) => ({ name: "market.csv", mimeType: "text/csv", buffer: Buffer.from(
    `Market,UPC,Period Ending,Dollar Sales,Unit Sales\nNorthway Grocers - Ontario,062345001074,${week},100,20\n`) });
  await page.goto("/hub");
  await page.getByTestId("hub-file").setInputFiles(file("2099-12-12"));
  await expect(page.getByTestId("hub-hold")).toContainText("dates in the future: 2099-12-12");
  await expect(page.getByTestId("hub-commit")).toBeDisabled();
  await page.getByTestId("hub-file").setInputFiles(file("2016-12-10"));
  await expect(page.getByTestId("hub-hold")).toContainText("weeks with no market data");
  await expect(page.getByTestId("hub-commit")).toBeDisabled();
  await page.getByLabel("The dates are right, load it anyway").check();
  await expect(page.getByTestId("hub-commit")).toBeEnabled();
  const now = { ...LOAD, kind: "file", file: "market.csv", status: "running", step: "Reading the files" };
  await page.route("**/api/loads/current", (route) => route.fulfill({ json: now }));
  await page.route("**/api/hub/commit", (route) => {                       // answered here: it would change the demo data
    expect(route.request().postDataJSON()).toMatchObject({ approve_gap: true, background: true });
    return route.fulfill({ status: 202, json: now });
  });
  await page.getByTestId("hub-commit").click();
  await expect(page.getByTestId("load-progress")).toBeInViewport();        // the button is far below it
});

test("a tag added before a slow page load finishes stays on screen", async ({ page }) => {
  const tag = "E2E slow load";
  await page.request.post("/api/attributes/delete", { data: { name: tag } });
  let late = 0;
  await page.route("**/api/attributes", async (route) => {      // the first list, read before the tag exists, arrives late
    const old = await route.fetch();
    await new Promise((r) => setTimeout(r, 3000));
    await route.fulfill({ response: old });
    late++;
  });
  await page.goto("/products");
  await page.getByLabel("Name").fill(tag);
  await page.getByRole("button", { name: "Add tag" }).click();
  await expect(page.getByTestId("tag-list")).toContainText(tag);
  await expect.poll(() => late).toBeGreaterThan(0);
  await page.waitForTimeout(500);
  await expect(page.getByTestId("tag-list")).toContainText(tag);
  await page.request.post("/api/attributes/delete", { data: { name: tag } });
});

test("each retailer card downloads a buyer deck", async ({ page }) => {
  await page.goto("/talking-points");
  await expect(page.getByTestId("deck-download")).toHaveCount(4);
  const [dl] = await Promise.all([page.waitForEvent("download"), page.getByTestId("deck-download").first().click(),
    expect(page.getByTestId("deck-download").first()).toHaveText("Building the deck…")]);
  expect(dl.suggestedFilename()).toMatch(/^buyer_deck_.+\.pptx$/);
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

test("a rebuild shows its steps, asks for a reason when held, and is picked up again after leaving", async ({ page }) => {
  const sent: unknown[] = [];                                       // answered here, so the demo data stays as it is
  let now: object | null = null;
  await page.route("**/api/loads/current", (route) => route.fulfill({ json: now }));
  await page.route("**/api/pipeline/run", async (route) => {
    sent.push(route.request().postDataJSON());
    now = { ...LOAD, status: "running", step: "Checking the data" };
    await route.fulfill({ status: 202, json: now });
  });
  await page.route("**/api/loads/approve", async (route) => {
    sent.push(route.request().postDataJSON());
    now = { ...LOAD, id: "l2", status: "running" };
    await route.fulfill({ status: 202, json: now });
  });
  await page.goto("/quality");
  await page.getByRole("button", { name: "Re-run pipeline and checks" }).click();
  await expect(page.getByTestId("load-progress")).toContainText("Step 2 of 2: checking the data");
  await expect(page.getByTestId("load-progress")).toContainText("The last one took 18 s");

  await page.goto("/hub");                                          // another page, as if it had been closed
  await expect(page.getByTestId("load-progress")).toContainText("Started by Priya");
  now = { ...LOAD, status: "held", error: "Not published, because the numbers look wrong. Sales already loaded would change." };
  await expect(page.getByTestId("held")).toContainText("Sales already loaded would change");
  await expect(page.getByRole("button", { name: "Publish anyway" })).toBeDisabled();
  await page.getByLabel("Why they are right").fill("The vendor restated its history");
  await page.getByRole("button", { name: "Publish anyway" }).click();
  await expect(page.getByTestId("load-progress")).toContainText("Waiting to start");
  now = { ...LOAD, id: "l2", status: "done", result: { issues: 12 } };
  await expect(page.getByTestId("hub-msg")).toContainText("12 issues");
  await expect(page.getByTestId("load-progress")).toHaveCount(0);
  expect(sent).toEqual([{ background: true }, { id: "l1", note: "The vendor restated its history" }]);
});

test("a load that failed says so until somebody closes it", async ({ page }) => {
  let closed: unknown = null;
  await page.route("**/api/loads/current", (route) => route.fulfill({ json: { ...LOAD, kind: "file", file: "week.csv", status: "failed", error: "It stopped before it finished, so nothing changed." } }));
  await page.route("**/api/loads/dismiss", (route) => { closed = route.request().postDataJSON(); return route.fulfill({ json: { ok: true } }); });
  await page.goto("/hub");
  await expect(page.getByTestId("load-failed")).toContainText("week.csv");
  await page.getByRole("button", { name: "Close" }).click();
  await expect(page.getByTestId("load-failed")).toHaveCount(0);
  await expect.poll(() => closed).toEqual({ id: "l1" });
});

test("the versions list shows the live one and asks why before going back", async ({ page }) => {
  const real = await (await page.request.get("/api/versions")).json();      // once: the page asks again just as the test ends
  await page.route("**/api/versions?*", (route) => route.fulfill({ json: [real[0], { ...real[0], id: "older", live: false }] }));
  let asked: unknown = null;
  await page.route("**/api/versions/use", async (route) => {
    asked = route.request().postDataJSON();
    await route.fulfill({ json: { put_aside: ["bad.csv"], brought_back: [] } });
  });
  await page.goto("/quality");
  await expect(page.getByTestId("versions")).toContainText("live");
  await page.getByRole("button", { name: "Go back to this" }).click();
  await expect(page.getByRole("button", { name: "Make it live" })).toBeDisabled();
  await page.getByLabel("Why", { exact: true }).fill("Wrong units");
  await page.getByRole("button", { name: "Make it live" }).click();
  await expect(page.getByText("Put aside in the data folder's held/: bad.csv")).toBeVisible();
  expect(asked).toEqual({ id: "older", note: "Wrong units" });
});

test("in a medium-width window every card on Data health is full width", async ({ page }) => {
  await page.setViewportSize({ width: 1024, height: 800 });
  await page.goto("/quality");
  await expect(page.getByTestId("versions")).toContainText("live");
  const widths = await page.locator(".g3 > .card").evaluateAll((cards) => cards.map((c) => (c as HTMLElement).offsetWidth));
  expect(Math.min(...widths)).toBeGreaterThan(600);
});
