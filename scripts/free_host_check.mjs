// Uses the app the way people would, on servers with a free host's limits (scripts/free_host_test.sh starts them).
// Fails when a page errors or takes longer than LIMIT_S. Run from web/, where Playwright is installed.
import { createRequire } from "node:module";
const { chromium } = createRequire(`${process.cwd()}/`)("@playwright/test");

const SITE = process.env.SITE ?? "http://localhost:3000";
const API = process.env.API ?? "http://localhost:8000";
const PASSWORD = process.env.CHECK_PASSWORD;
const LIMIT_S = 30;                                  // the web server gives up on the API after 30 seconds
const PAGES = ["/", "/ask", "/products", "/alerts", "/quality", "/availability", "/sales", "/forecast", "/share", "/stores",
  "/pricing", "/panel", "/promotions", "/trade-spend", "/planner", "/opportunities", "/assortment", "/premium", "/calendar",
  "/reports", "/talking-points", "/exports", "/hub"];
const problems = [];
const say = (name, seconds, note = "") => console.log(`${name.padEnd(34)} ${seconds.toFixed(1).padStart(6)} s  ${note}`);
const expect = (ok, what) => { console.log(`${ok ? "ok  " : "FAIL"}  ${what}`); if (!ok) problems.push(what); };
const since = (t) => (Date.now() - t) / 1000;

const browser = await chromium.launch();

async function signIn(who) {
  const context = await browser.newContext({ baseURL: SITE });
  const page = await context.newPage();
  await page.goto("/forecast");
  expect(page.url().includes("/login"), `${who}: a page without signing in leads to the sign-in page`);
  const t = Date.now();
  await page.getByLabel("User name").fill(who);
  await page.getByLabel("Password").fill(PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await page.waitForURL((u) => !u.pathname.startsWith("/login"), { timeout: 60_000 });
  say(`sign in as ${who}`, since(t));
  return { context, page };
}

async function timed(name, work) {
  const t = Date.now();
  const status = await work();
  const s = since(t);
  say(name, s, `status ${status}`);
  if (status !== 200) problems.push(`${name}: status ${status}`);
  if (s > LIMIT_S) problems.push(`${name}: ${s.toFixed(0)} s`);
}

// COLD_ONLY: just the first page after a start, when nothing is worked out yet
if (process.env.COLD_ONLY) {
  const { page } = await signIn("check-viewer");
  const failed = [];
  page.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 400) failed.push(`${r.status()} ${new URL(r.url()).pathname}`); });
  const t = Date.now();
  await page.goto("/", { timeout: 120_000 });
  await page.waitForLoadState("networkidle", { timeout: 120_000 }).catch(() => failed.push("never finished loading"));
  say("/ after a start", since(t), failed.join("; "));
  await browser.close();
  process.exit(failed.length || since(t) > LIMIT_S ? 1 : 0);
}

// who gets in
expect((await fetch(`${SITE}/api/overview`)).status === 401, "the site refuses data without signing in");
expect((await fetch(`${API}/api/overview`)).status === 401, "the API refuses calls without its key");
expect((await fetch(`${API}/docs`)).status === 404, "the API's documentation page is hidden");

const viewer = await signIn("check-viewer");
const refused = async (what, res) => expect((await res).status() === 403, `a viewer can't ${what}`);
await refused("build a deck", viewer.context.request.get("/api/deck?banner=ValuMax"));
await refused("build a report", viewer.context.request.post("/api/report"));
await refused("read the activity log", viewer.context.request.get("/api/audit"));
await viewer.context.close();

// every page, one after another, as an analyst
const { context, page } = await signIn("check-analyst");
let failed = [];
page.on("response", (r) => { if (r.url().includes("/api/") && r.status() >= 400) failed.push(`${r.status()} ${new URL(r.url()).pathname}`); });
page.on("pageerror", (e) => failed.push(`page error: ${e.message}`));
for (const path of PAGES) {
  failed = [];
  const t = Date.now();
  await page.goto(path, { timeout: 120_000 });
  await page.waitForLoadState("networkidle", { timeout: 120_000 }).catch(() => failed.push("never finished loading"));
  const s = since(t);
  if (await page.getByTestId("waking").count()) failed.push("shows the waking-up notice");
  if (await page.getByText("Could not load").count()) failed.push("shows 'Could not load'");
  say(path, s, failed.join("; "));
  if (failed.length) problems.push(`${path}: ${failed.join("; ")}`);
  if (s > LIMIT_S) problems.push(`${path}: ${s.toFixed(0)} s`);
}

const api = context.request;
expect((await api.post("/api/hub/commit", { data: {} })).status() === 403, "nobody can load a file");
const banners = (await (await api.get("/api/filters")).json()).banners;
for (const b of banners) {
  await timed(`deck, ${b}`, async () => (await api.get(`/api/deck?banner=${encodeURIComponent(b)}`, { timeout: 120_000 })).status());
}
await timed("weekly report", async () => (await api.post("/api/report", { timeout: 120_000 })).status());
await timed("Power BI export", async () => (await api.post("/api/powerbi", { timeout: 120_000 })).status());
await timed("a question", async () => (await api.post("/api/ask", { data: { question: "share by brand" }, timeout: 120_000 })).status());
await timed("what-if on the planner", async () => (await api.get("/api/plan?funded_pct=0.3", { timeout: 120_000 })).status());
await browser.close();

if (problems.length) {
  console.log(`\nNO-GO: ${problems.length} problem(s)\n- ${problems.join("\n- ")}`);
  process.exit(1);
}
console.log("\nGO: every page worked within the limits");
