// Run via run.py only. The browser never receives an operator credential.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { createInterface } from "node:readline";

const { chromium, expect } = createRequire(resolve("package.json"))("@playwright/test");
const input = createInterface({ input: process.stdin })[Symbol.asyncIterator]();
const { site, prior, reviewer, target, control, cards } = JSON.parse((await input.next()).value);
assert.match(site, /^http:\/\/127\.0\.0\.1:\d+$/);
const ids = [control, target];
const endpoint = id => "/api/v2/programs/" + id;
const missing = "В этом выпуске нет подтверждённых условий поступления.";
const trace = [];
let phase = "launch";
let errors = 0;
let blockedLocalInjection = 0;
const watchdog = setTimeout(() => { console.error("Timeout", phase); process.exit(1); }, 120000);
const browser = await chromium.launch({ headless: true, channel: "chromium" });

async function read(page, id, suffix = "") {
  const response = await page.waitForResponse(site + endpoint(id) + suffix);
  const headers = response.headers();
  assert.equal(response.status(), 200);
  assert.equal(headers["x-db-mode"], "db2");
  assert.ok(headers["x-request-id"]);
  assert.match(headers["cache-control"], /no-store/);
  const card = await response.json();
  assert.equal(card.id, id);
  assert.equal(card.source.sha256, cards[id].source.sha256);
  assert.equal(headers["x-source-id"], card.source.sha256);
  assert.equal(headers["x-release-id"], card.release_id);
  trace.push({ phase, id, release: card.release_id, request: headers["x-request-id"], source: card.source.sha256 });
  return card;
}

async function pair(page, action) {
  const [a, b] = await Promise.all([...ids.map(id => read(page, id)), action()]);
  return [a, b];
}

async function verifyColumns(page, replies, release, initial) {
  await expect(page.locator("main article")).toHaveCount(2);
  for (const [index, id] of ids.entries()) {
    const reply = replies[index];
    const column = page.locator("main article").filter({ has: page.locator('a[href="/programs/cohort/' + id + '"]') });
    const admission = initial && id === target ? [] : cards[id].admission;
    assert.equal(reply.release_id, release);
    assert.deepEqual(reply.admission, admission);
    await expect(column.locator("[data-release]")).toHaveText(release);
    await expect(column.locator("[data-release]")).toHaveAttribute("data-release", release);
    await expect(column).toContainText("Набор " + cards[id].cohort);
    if (!admission.length) {
      await expect(column.getByText(missing)).toBeVisible();
      await expect(column.locator("[data-admission]")).toHaveCount(0);
    } else {
      await expect(column.locator("[data-admission]")).toContainText(admission[0].statement);
      await expect(column.getByText(missing)).toHaveCount(0);
    }
  }
}

async function exercise() {
  const context = await browser.newContext({ locale: "ru-RU", serviceWorkers: "block", reducedMotion: "reduce" });
  context.setDefaultTimeout(15000);
  context.on("page", tab => tab.on("pageerror", error => {
    console.error("pageerror", phase, error.name, error.message.match(/React error #\d+/)?.[0], error.stack?.match(/assets\/[\w.-]+.js:\d+:\d+/)?.[0]);
    errors++;
  }));
  await context.route("**/*", route => {
    if (new URL(route.request().url()).origin === site) return route.continue();
    const url = new URL(route.request().url());
    // A desktop security product can add a script to loopback HTML in full
    // Chromium. Block every off-origin request, count this one separately and
    // require the Python runner to verify that the build contains no such host.
    if (url.origin === "http://gc.kis.v2.scr.kaspersky-labs.com" &&
        /^\/[^/]+\/main\.js$/.test(url.pathname) && route.request().resourceType() === "script") {
      blockedLocalInjection++;
    } else {
      errors++;
    }
    return route.abort();
  });

  phase = "before";
  const page = await context.newPage();
  const cdp = await context.newCDPSession(page);
  await page.goto(site + "/programs");
  for (const id of ids) {
    await page.locator('[data-cohort="' + id + '"]').getByRole("button", { name: "Добавить в сравнение" }).click();
  }
  const before = await pair(page, () => page.getByRole("link", { name: /К сравнению/ }).click());
  await verifyColumns(page, before, prior, true);
  await page.evaluate(() => {
    window.focusCount = 0;
    window.blurCount = 0;
    window.addEventListener("focus", e => { if (e.isTrusted) window.focusCount++; });
    window.addEventListener("blur", e => { if (e.isTrusted) window.blurCount++; });
  });

  phase = "race";
  // Disable Playwright focus emulation AFTER navigation to the comparison.
  await cdp.send("Emulation.setFocusEmulationEnabled", { enabled: false });
  const race = await context.newPage();
  await race.bringToFront();
  await page.waitForFunction(() => window.blurCount > 0 && !document.hasFocus(), null, { polling: 100 });
  // Wait to SEND the second GET. Both payloads come from the normal server.
  const gate = Promise.withResolvers();
  const held = Promise.withResolvers();
  await race.route(site + endpoint(target), async route => {
    held.resolve();
    await gate.promise;
    await route.continue();
  });
  const first = read(race, control);
  const second = read(race, target);
  await race.goto(site + "/compare", { waitUntil: "domcontentloaded" });
  assert.deepEqual(await first, before[0]);
  await held.promise;
  await expect(race.locator("main article")).toHaveCount(0);
  process.stdout.write("READY\n");
  const current = (await input.next()).value;
  assert.ok(current && current !== prior);
  gate.resolve();
  const newer = await second;
  assert.equal(newer.release_id, current);
  await expect(race.getByRole("alert")).toContainText("Выпуск изменился");
  await expect(race.locator("main article, main [data-release], main [data-admission]")).toHaveCount(0);

  phase = "focus";
  const fresh = Promise.withResolvers();
  await page.route(site + endpoint(target), async route => {
    await expect(page.locator("main article, main [data-release], main [data-admission]")).toHaveCount(0);
    fresh.resolve();
    await route.continue();
  }, { times: 1 });
  const after = await pair(page, () => page.bringToFront());
  await fresh.promise;
  await page.waitForFunction(() => window.focusCount > 0 && document.hasFocus());
  await verifyColumns(page, after, current, false);
  assert.deepEqual(after[1], newer);
  const updated = page.locator('main article').filter({ hasText: "Набор 2026" });
  await updated.getByText("Предметы и минимумы", { exact: true }).click();
  const rows = updated.locator("tbody tr");
  await expect(rows).toHaveCount(7);
  for (const row of await rows.all()) {
    await expect(row.locator("td").last()).toHaveText("47");
  }

  phase = "history";
  const editor = await context.newPage();
  await editor.goto(site + "/editor?id=" + target);
  await editor.getByRole("button", { name: "Загрузить карточку" }).click();
  await expect(editor.locator("[data-release]")).toHaveAttribute("data-release", current);
  await editor.locator('input[type="password"]').fill(reviewer);
  await editor.getByLabel("Идентификатор выпуска", { exact: true }).fill(prior);
  const [history] = await Promise.all([
    read(editor, target, "/history/" + prior),
    editor.getByRole("button", { name: "Открыть историю" }).click(),
  ]);
  assert.deepEqual(history, before[1]);
  const region = editor.getByRole("region", { name: "История" });
  await expect(region.locator("[data-release]")).toHaveAttribute("data-release", prior);
  await expect(region.getByText(missing)).toBeVisible();
  await expect(region.locator("[data-admission]")).toHaveCount(0);
  assert.equal(errors, 0);
  return { trace, blockedLocalInjection, mixedReadRefused: true, trustedFocus: true, minima47: 7, identicalHistory: true };
}

try {
  const result = await exercise();
  process.stdout.write(JSON.stringify(result) + "\n");
} catch (error) {
  // Never echo a Playwright call log containing a password input.
  console.error("Comparison failed", phase, error.name, error.stack?.match(/compare\.mjs:\d+:\d+/)?.[0]);
  process.exitCode = 1;
} finally {
  process.stdin.destroy();
  await browser.close();
  clearTimeout(watchdog);
}
