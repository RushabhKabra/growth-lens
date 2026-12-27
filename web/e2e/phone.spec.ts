import { expect, test } from "@playwright/test";

// Phone layout: nothing cut off at the right edge, the page title near the top, the menu behind a button.
const PAGES = ["/", "/hub", "/quality", "/sales", "/share", "/pricing", "/promotions", "/panel", "/opportunities", "/reports", "/ask",
  "/exports", "/trade-spend", "/premium", "/talking-points", "/calendar", "/planner", "/alerts", "/forecast", "/products",
  "/availability", "/stores", "/assortment", "/datasets", "/brand-prices"];

test.use({ isMobile: true, hasTouch: true, viewport: { width: 390, height: 844 } });

for (const width of [390, 360]) {
  test(`every page fits a ${width}px phone`, async ({ page }) => {
    test.setTimeout(240_000);
    await page.setViewportSize({ width, height: 844 });
    for (const url of PAGES) {
      await page.goto(url);
      await page.waitForLoadState("networkidle");
      const r = await page.evaluate((w) => {
        // The body clips sideways overflow, so look for elements past the edge that sit in no scrolling box.
        const scrolls = (e: Element | null): boolean =>
          !!e && e !== document.body && (/auto|scroll/.test(getComputedStyle(e).overflowX) || scrolls(e.parentElement));
        const cut = [...document.querySelectorAll("body *")].filter((e) => {
          const b = e.getBoundingClientRect();
          return b.width > 0 && b.right > w + 1 && !scrolls(e);
        }).map((e) => `${e.tagName}.${e.getAttribute("class") ?? ""}`);
        return { cut: cut.slice(0, 5), title: document.querySelector("h1")!.getBoundingClientRect().top };
      }, width);
      expect(r.cut, `${url} is cut off`).toEqual([]);
      expect(r.title, `${url} title is too far down`).toBeLessThan(300);
    }
  });
}

test("the phone menu opens, goes to a page and closes", async ({ page }) => {
  await page.goto("/");
  const menu = page.getByRole("button", { name: "Menu" });
  const link = page.getByRole("link", { name: "Market share", exact: true });
  await expect(link).toBeHidden();
  await menu.click();
  await expect(page.getByRole("button", { name: "Close" })).toHaveAttribute("aria-expanded", "true");
  await link.click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Market share");
  await expect(link).toBeHidden();
  // The last column used to be cut off with no way to reach it.
  const change = page.getByTestId("share-table").getByRole("columnheader", { name: "Change" });
  await expect(async () => {                       // again if the page was still filling in and moved it
    await change.scrollIntoViewIfNeeded();
    await expect(change).toBeInViewport({ ratio: 0.9, timeout: 1000 });
  }).toPass({ timeout: 15_000 });
});
