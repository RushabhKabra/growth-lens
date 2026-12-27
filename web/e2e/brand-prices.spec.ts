import { expect, test } from "@playwright/test";

// No screenshots here: this page can hold a person's own data, and docs/screenshots is published.
const NAME = `e2e made-up prices ${Date.now()}`;

test("our brands are compared with others from a loaded price file", async ({ page }) => {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const rows = ["Date,Store,Brand,Product Name,Size,Price"];
  for (let i = 0; i < 70; i++) {
    const d = new Date(Date.UTC(2024, 0, 6 + 7 * i)).toISOString().slice(0, 10);
    for (const s of ["North", "South"]) for (const [b, p, g, x] of [["Testloaf", "White Bread", "500g", 2], ["Rival A", "Soft White Bread", "500g", 4], ["Rival B", "White Bread Loaf", "1 kg", 8], ["Rival C", "Old White Bread", "500g", 4]])
      rows.push(`${d},${s},${b},${p},${g},${x}`);
  }
  await page.goto("/datasets");
  await page.getByTestId("dataset-file").setInputFiles({ name: "prices.csv", mimeType: "text/csv", buffer: Buffer.from(rows.join("\n")) });
  await page.getByTestId("dataset-name").fill(NAME);
  await page.getByTestId("dataset-load").click();
  await expect(page.getByTestId("dataset")).toBeVisible();

  await page.reload();
  await page.getByRole("link", { name: "Brand prices" }).click();
  await page.getByTestId("brand-search").fill("testl");
  await page.getByLabel("Testloaf").check();
  await page.getByTestId("brands-save").click();
  await expect(page.getByTestId("our-brands")).toContainText("Testloaf");
  await expect(page.getByTestId("brand-kpis")).toContainText("50% lower than other brands");
  await expect(page.getByTestId("gap-shops")).toContainText("North");
  await page.getByLabel("Compare with").selectOption("Rival B");
  await expect(page.getByTestId("brand-kpis")).toContainText("50% lower than Rival B");
  await expect(page.getByTestId("same-product")).toContainText("White Bread");

  await page.goto("/datasets");
  await page.locator("label", { hasText: /^Dataset/ }).locator("select").selectOption({ label: NAME });       // another test may have loaded one since
  await page.getByTestId("dataset-remove").click();
  await page.getByTestId("dataset-remove-yes").click();
  await expect(page.getByText(NAME)).toHaveCount(0);
  expect(errors).toEqual([]);
});
