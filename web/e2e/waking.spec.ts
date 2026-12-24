import { expect, test } from "@playwright/test";

test("a sleeping server gets a waking-up notice, then the page opens by itself", async ({ page }) => {
  let asleep = true;
  await page.route("**/api/**", (route) => (asleep ? route.fulfill({ status: 502, contentType: "text/html", body: "<p>starting</p>" }) : route.continue()));
  await page.goto("/");
  await expect(page.getByTestId("waking")).toContainText("Waking up");
  asleep = false;
  await expect(page.getByText("Our sales, 52 weeks")).toBeVisible({ timeout: 20_000 });
  await expect(page.getByTestId("waking")).toHaveCount(0);
});

test("one failed request on a working server shows its own error, not the notice", async ({ page }) => {
  await page.route("**/api/forecast**", (route) => route.fulfill({ status: 500, contentType: "application/json", body: '{"detail":"broken"}' }));
  await page.goto("/forecast");
  await expect(page.getByText("Could not load: broken")).toBeVisible();
  await page.waitForTimeout(1500);
  await expect(page.getByTestId("waking")).toHaveCount(0);
});
