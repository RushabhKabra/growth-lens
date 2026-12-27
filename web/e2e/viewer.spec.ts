import { expect, test } from "@playwright/test";

// The server refuses a viewer (tests/test_auth.py). This checks that the pages don't offer what it would refuse.
const PAGES: [string, string, string][] = [       // page, something everyone sees once it has loaded, what only editors get
  ["/", "[data-testid=kpi-sales]", "text=Build weekly report"],
  ["/reports", "text=How the numbers stay honest", "[data-testid=report-run]"],
  ["/exports", "text=docs/POWERBI_GUIDE.md", "[data-testid=pbi-run]"],
  ["/talking-points", "[data-testid=talking-points] li", "[data-testid=deck-download]"],
  ["/quality", "td.lead", "button:text-matches('Re-run|Acknowledge|Go back')"],
  ["/alerts", "[data-testid=alert-detail]", "[data-testid=ack-form]"],
  ["/products", "[data-testid=tag-grid] input", "button:text-matches('Delete|Add tag')"],
  ["/hub", "text=Loaded in the current model", "[data-testid=hub-file]"],
  ["/datasets", "text=Add a file", "[data-testid=dataset-file]"],
];

for (const role of ["viewer", "analyst"]) {
  test(`a signed-in ${role} is offered only what they can do`, async ({ page }) => {
    await page.route("**/api/auth/me", (r) => r.fulfill({ json: { mode: "accounts", user: "sam", role, sso: null } }));
    for (const [path, loaded, control] of PAGES) {
      await page.goto(path);
      await expect(page.locator(loaded).first(), path).toBeVisible();
      await expect(page.getByTestId("account"), path).toContainText(role);
      if (role === "viewer") await expect(page.locator(control), path).toHaveCount(0);
      else await expect(page.locator(control).first(), path).toBeVisible();
      if (path === "/products") {
        const box = page.locator("[data-testid=tag-grid] input").first();
        await (role === "viewer" ? expect(box).toBeDisabled() : expect(box).toBeEnabled());
      }
    }
  });
}

test("the online demo doesn't offer an admin a rebuild it would refuse", async ({ page }) => {
  await page.route("**/api/auth/me", (r) => r.fulfill({ json: { mode: "accounts", user: "sam", role: "admin", sso: null } }));
  await page.route("**/api/hub/sources", async (r) => {
    const response = await r.fetch();
    await r.fulfill({ response, json: { ...(await response.json()), uploads: false } });
  });
  const asked = page.waitForResponse("**/api/hub/sources");
  await page.goto("/quality");
  await asked;
  await expect(page.locator("button", { hasText: "Acknowledge" }).first()).toBeVisible();   // the rest of an admin's page is there
  await expect(page.locator("button", { hasText: "Re-run" })).toHaveCount(0);
});
