import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { resolve } from "node:path";

const { chromium, expect } = createRequire(resolve("package.json"))("@playwright/test");
const { site, admin, phase, pin, password, release } = JSON.parse(readFileSync(0, "utf8"));
assert.match(site, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.match(admin, /^https:\/\/studio\.localhost:\d+$/);
const initial = JSON.parse(readFileSync("src/shared/site-content/defaults.json", "utf8")).home.prefix;
const neutral = JSON.parse(readFileSync("src/shared/site-content/db2.json", "utf8")).footer.description;
const browser = await chromium.launch({ args: [
  "--no-proxy-server", "--host-resolver-rules=MAP studio.localhost 127.0.0.1",
  "--ignore-certificate-errors-spki-list=" + pin,
] });
try {
  const context = await browser.newContext({ serviceWorkers: "block", reducedMotion: "reduce" });
  let blocked = 0, errors = 0;
  context.on("weberror", () => { errors++; });
  await context.route("**/*", route => {
    const url = new URL(route.request().url());
    if ((url.origin === site || (phase === "publish" && url.origin === admin))
      && !url.pathname.startsWith("/insights/")) return route.continue();
    blocked++;
    return route.abort();
  });
  const page = await context.newPage();
  const checks = [];
  async function homepage(step, prefix, verifyCatalog = false) {
    const response = page.waitForResponse(site + "/data/site-content.json");
    const catalog = verifyCatalog && page.waitForResponse(r => r.url().startsWith(site + "/api/v2/programs"));
    await page.goto(site);
    const doc = await response;
    assert.equal(doc.status(), phase === "publish" ? 200 : 503);
    assert.equal(doc.headers()["cache-control"], "no-store");
    if (phase === "publish") {
      assert.equal(doc.headers()["x-site-content"], "studio-db2");
      assert.equal((await doc.json()).home.prefix, prefix);
    }
    await expect(page.locator("h1").getByText(prefix, { exact: true })).toBeVisible();
    const description = prefix === initial ? neutral : "Подвал сайта — " + prefix;
    await expect(page.locator("#site-footer").getByText(description, { exact: true })).toBeVisible();
    if (catalog) {
      await page.evaluate(() => window.scrollBy(0, window.innerHeight));
      const reply = await catalog;
      assert.equal(reply.headers()["x-db-mode"], "db2");
      const data = await reply.json();
      assert.equal(data.release_id, release);
      await expect(page.locator("article h2 a").first()).toHaveText(data.items[0].name);
    }
    checks.push(step);
  }
  if (phase === "publish") {
    const editor = await context.newPage();
    await editor.goto(admin + "/login");
    await editor.locator("[name=username]").fill("admin");
    await editor.locator("[name=password]").fill(password);
    await editor.locator("button[type=submit]").click();
    await expect(editor.locator('a[target="_blank"][href="' + site + '/"]')).toBeVisible();
    const prefix = editor.locator('[name="home.prefix"]');
    const change = async (action, text) => {
      if (text) {
        await prefix.fill(text);
        await editor.locator('[name="footer.description"]').fill("Подвал сайта — " + text);
      }
      await editor.locator('button[value="' + action + '"]').click();
      await editor.waitForURL(admin + "/content?status=" + action);
      await expect(editor.locator(".alert-success")).toBeVisible();
    };
    const first = "Первая редакция";
    const second = "Вторая редакция";
    await homepage("initial", initial);
    await change("draft", first);
    await homepage("draft hidden", initial);
    await change("publish", first);
    await homepage("published", first, true);
    await change("publish", second);
    await homepage("republished", second);
    await change("undo");
    await homepage("previous publication restored", first);
  } else {
    await homepage("503 with explicit defaults", initial, true);
  }
  assert.equal(errors, 0);
  assert.equal(blocked, 0);
  console.log(JSON.stringify({ phase, checks, release, blocked, errors }));
} finally {
  await browser.close();
}
