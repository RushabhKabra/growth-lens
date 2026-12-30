import { expect, test } from "@playwright/test";

// No screenshots here: this page can hold a person's own data, and docs/screenshots is published.
const NAME = `e2e made-up shop ${Date.now()}`;

test("any sales file can be loaded, looked at and removed", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const rows = ["Day;Artikel Name;Item;Shop;Qty;Price"];
  for (let i = 0; i < 70; i++) {
    const d = new Date(Date.UTC(2024, 0, 7 + i)).toISOString().slice(0, 10);
    for (const [item, qty, price] of [["Loaf", 10, "2,50"], ["Bun", 4, "1,00"]]) rows.push(`${d};x;${item};North;${qty};${price}`);
  }
  await page.goto("/datasets");
  await page.getByTestId("dataset-file").setInputFiles({ name: "shop.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")) });
  await expect(page.getByLabel("Column for Units sold")).toHaveValue("Qty");
  await expect(page.getByLabel("Column for Date", { exact: true })).toHaveValue("Day");
  await page.getByTestId("dataset-name").fill(NAME);
  await page.getByTestId("dataset-load").click();

  await expect(page.getByTestId("total-sales")).toContainText("2,030");            // 70 days x (25 + 4)
  await expect(page.getByTestId("dataset-trend")).toBeVisible();
  await expect(page.getByTestId("dataset-missing")).toContainText("Promotions");
  await expect(page.getByTestId("dataset-notes")).toContainText("units times price");
  await page.getByLabel("Break down by").selectOption("product");
  await expect(page.getByTestId("dataset-breakdown").locator("tbody tr").first()).toContainText("Loaf");
  await page.getByLabel("Measure").selectOption("units");
  await expect(page.getByTestId("dataset-breakdown")).toContainText("71.4%");
  await expect(page.getByTestId("synthetic-banner")).toHaveCount(0);

  // next week's file: two days are there already
  const next = ["Day;Artikel Name;Item;Shop;Qty;Price"];
  for (let i = 68; i < 77; i++) next.push(`${new Date(Date.UTC(2024, 0, 7 + i)).toISOString().slice(0, 10)};x;Loaf;North;10;2,50`);
  await page.getByTestId("more-file").setInputFiles({ name: "next.csv", mimeType: "text/csv", buffer: Buffer.from(next.join("\n")) });
  await expect(page.getByTestId("more-found")).toContainText("4 rows are already there for the same 2 days");
  await expect(page.getByTestId("more-replace")).toBeChecked();
  await page.getByTestId("more-go").click();
  await expect(page.getByTestId("more-files")).toContainText("next.csv");
  await expect(page.getByTestId("total-units")).toContainText("1,042");            // 68 days x 14 + 9 days x 10
  await page.getByTestId("more-undo").click();
  await page.getByTestId("more-undo-yes").click();
  await expect(page.getByTestId("more-files")).toHaveCount(0);
  await expect(page.getByTestId("total-units")).toContainText("980");

  await page.getByTestId("dataset-remove").click();
  await page.getByTestId("dataset-remove-yes").click();
  await expect(page.getByText(NAME)).toHaveCount(0);
  expect(errors).toEqual([]);
});

test("a file it can't use is explained", async ({ page }) => {
  await page.goto("/datasets");
  await page.getByTestId("dataset-file").setInputFiles({ name: "colours.csv", mimeType: "text/csv", buffer: Buffer.from("Product,Colour\nLoaf,brown\n") });
  await expect(page.getByText("Choose the column with units sold, sales value or the price.")).toBeVisible();
  await expect(page.getByTestId("dataset-load")).toBeDisabled();
});

test("two years of weekly sales get a forecast, and a price doesn't", async ({ page }) => {
  const weeks = Array.from({ length: 104 }, (_, i) => new Date(Date.UTC(2024, 0, 6 + 7 * i)).toISOString().slice(0, 10));
  const rows = ["Week,Product,Units,Sales", ...weeks.map((w, i) => `${w},Loaf,${100 + i},${(100 + i) * 2}`), ...weeks.map((w, i) => `${w},Roll,${20 + (i % 3)},${40 + 2 * (i % 3)}`), ...weeks.slice(90).map((w) => `${w},Bun,5,10`)];
  await page.goto("/datasets");
  await page.getByTestId("dataset-file").setInputFiles({ name: "weeks.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")) });
  await page.getByTestId("dataset-name").fill(`E2E made-up weeks ${Date.now()}`);
  await page.getByTestId("dataset-load").click();
  await expect(page.getByTestId("dataset-forecast")).toContainText("Sales: the next 13 weeks");
  const [report] = await Promise.all([page.waitForEvent("download"), page.getByTestId("dataset-report").click()]);
  expect(report.suggestedFilename()).toMatch(/^e2e-made-up-weeks-.*-report-2025-12-27\.pdf$/);
  await expect(page.getByTestId("dataset-forecast-trust")).toContainText("13 past starting points");
  await expect(page.getByTestId("dataset-forecast-chart").locator("path.recharts-line-curve").first()).toBeVisible();
  await expect(page.getByTestId("dataset-forecasts").locator("tr", { hasText: "Loaf" })).toContainText("%");
  await expect(page.getByTestId("dataset-forecasts").locator("tr", { hasText: "Bun" })).toContainText("there are 14");
  const table = page.getByTestId("dataset-forecasts"), names = () => table.locator("tbody tr td:first-child").allInnerTexts();
  expect(await names()).toEqual(["Loaf", "Roll", "Bun"]);
  await table.getByRole("button", { name: "Forecast" }).click();
  await table.getByRole("button", { name: "Forecast" }).click();
  await expect(table.locator("th[aria-sort=ascending]")).toContainText("Forecast");
  expect(await names()).toEqual(["Roll", "Loaf", "Bun"]);                                 // smallest first, no forecast last
  await table.locator("tr", { hasText: "Bun" }).click();
  await expect(page.getByTestId("row-forecast")).toHaveCount(0);
  await table.locator("tr", { hasText: "Roll" }).press("Enter");
  await expect(page.getByTestId("row-forecast")).toContainText("Roll: the next 13 weeks");
  await expect(page.getByTestId("row-forecast-chart").locator("path.recharts-line-curve").first()).toBeVisible();
  await page.getByRole("button", { name: "Close chart" }).click();
  await expect(page.getByTestId("row-forecast")).toHaveCount(0);
  await page.getByLabel("Measure").selectOption("price");
  await expect(page.getByTestId("dataset-missing")).toContainText("not prices");
  await expect(page.getByTestId("dataset-forecast")).toHaveCount(0);
  await page.getByTestId("dataset-remove").click();
  await page.getByTestId("dataset-remove-yes").click();
});

test("the Assistant answers questions about a loaded file", async ({ page }) => {
  const name = `${NAME} questions`;
  const weeks = Array.from({ length: 104 }, (_, i) => new Date(Date.UTC(2024, 0, 6 + 7 * i)).toISOString().slice(0, 10));
  const rows = ["Week,Store,Product,Units,Sales", ...weeks.flatMap((w, i) => [`${w},North,Loaf,${i < 52 ? 100 : 80},${i < 52 ? 200 : 160}`, `${w},South,Loaf,50,100`])];
  await page.goto("/datasets");
  await page.getByTestId("dataset-file").setInputFiles({ name: "questions.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")) });
  await page.getByTestId("dataset-name").fill(name);
  await page.getByTestId("dataset-load").click();
  await expect(page.getByTestId("total-sales")).toContainText("29.1K");
  await page.getByTestId("dataset-ask").click();
  await expect(page.getByRole("combobox", { name: "Ask about" }).locator("option:checked")).toHaveText(name);
  await page.getByTestId("ask-input").fill("which store is losing sales");
  await page.getByTestId("ask-submit").click();
  const first = page.getByTestId("ask-result").locator("tbody tr").first();
  await expect(first).toContainText("North");
  await expect(first).toContainText("-20");
  await expect(page.getByTestId("ask-sql")).toHaveCount(0);
  await page.getByTestId("ask-input").fill("units in December");
  await page.getByTestId("ask-submit").click();
  await expect(page.getByTestId("ask-ignored")).toContainText("december");
  await page.getByTestId("ask-input").fill("hello there");
  await page.getByTestId("ask-submit").click();
  const offers = page.getByTestId("ask-offers").getByRole("button");
  await expect(offers).toHaveCount(4);
  for (const q of await offers.allTextContents()) {            // each one it offers works
    await page.getByTestId("ask-input").fill("hello there");
    await page.getByTestId("ask-submit").click();
    await page.getByTestId("ask-offers").getByRole("button", { name: q, exact: true }).click();
    await expect(page.getByTestId("ask-offers")).toHaveCount(0);
    await expect(page.getByTestId("ask-thread")).toContainText(q);
  }
  await page.getByRole("combobox", { name: "Ask about" }).selectOption("");
  await expect(page.getByTestId("ask-result")).toHaveCount(0);
  await page.goto("/datasets");
  await page.getByRole("combobox", { name: "Dataset" }).selectOption({ label: name });
  await expect(page.getByTestId("total-sales")).toContainText("29.1K");
  await page.getByTestId("dataset-remove").click();
  await page.getByTestId("dataset-remove-yes").click();
  await expect(page.getByText(name)).toHaveCount(0);
});
