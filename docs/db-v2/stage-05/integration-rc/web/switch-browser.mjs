// Reversible deployment rehearsal. No substitution of the API, frontend, or data.
import { createRequire } from "node:module";
import { resolve } from "node:path";
import { writeFile } from "node:fs/promises";
import assert from "node:assert/strict";
import { createHash } from "node:crypto";
const { chromium, expect } = createRequire(resolve("package.json"))(
  "@playwright/test",
);
const {
  WEB_ORIGIN: origin,
  DB2_EDITOR_TOKEN: role,
  MODE: mode,
  OUTPUT: file,
} = process.env;
assert.match(origin, /^http:\/\/127\.0\.0\.1:\d+$/);
assert.ok(["start", "reference", "recovered"].includes(mode));
const modern = mode !== "reference";
const browser = await chromium.launch({
  headless: true,
  env: Object.fromEntries(
    Object.entries(process.env).filter(([k]) => !k.startsWith("DB2_")),
  ),
});
const info = {
  mode,
  checks: [],
  api: {},
  badResponses: [],
  external: 0,
  pageErrors: 0,
  wrongMode: 0,
};
let step = "setup";
const tag = (text) => createHash("sha256").update(text).digest("hex");
async function isolated() {
  const c = await browser.newContext({
    locale: "ru-RU",
    serviceWorkers: "block",
    reducedMotion: "reduce",
  });
  await c.route("**/*", (route) => {
    const u = new URL(route.request().url());
    if (u.origin !== origin) {
      info.external++;
      return route.abort();
    }
    return route.continue();
  });
  c.on("response", (response) => {
    const u = new URL(response.url());
    if (!u.pathname.startsWith("/api/")) return;
    const h = response.headers();
    const k = u.pathname.slice(5, 7) + "." + response.status();
    info.api[k] = (info.api[k] || 0) + 1;
    if (
      modern &&
      (h["x-db-mode"] !== "db2" ||
        !h["x-request-id"] ||
        !h["cache-control"]?.includes("no-store"))
    )
      info.wrongMode++;
    if (
      !modern &&
      (u.pathname.startsWith("/api/v2/") || h["x-db-mode"] === "db2")
    )
      info.wrongMode++;
    if (
      response.status() >= 400 &&
      !(
        mode === "start" &&
        u.pathname === "/api/v2/programs/nn-rpis-2025/publish" &&
        response.status() === 409
      )
    )
      info.badResponses.push({
        status: response.status(),
        path: u.pathname.split("/").slice(1, 4).join("/"),
      });
  });
  c.on("page", (p) => p.on("pageerror", () => info.pageErrors++));
  c.setDefaultTimeout(20000);
  return c;
}
const button = (page, name) => page.getByRole("button", { name, exact: true });
const goto = async (p, path) => {
  const response = await p.goto(origin + path, {
    waitUntil: "domcontentloaded",
  });
  assert.equal(response.status(), 200);
};
const check = () => info.checks.push(step);
async function legacyView(c) {
  step = "search-legacy-query";
  const page = await c.newPage();
  const cdp = await c.newCDPSession(page);
  await cdp.send("Network.enable");
  await cdp.send("Network.emulateNetworkConditions", {
    offline: false,
    latency: 160,
    downloadThroughput: -1,
    uploadThroughput: -1,
  });
  info.browser_delay_ms = 160;
  await goto(page, "/programs?q=01.03.03&scope=bmstu");
  const q = page.locator("#program-search");
  await expect(q).toHaveValue("01.03.03", { timeout: 20000 });
  await expect(page.locator('[data-program-code="01.03.03-02"]')).toBeVisible({
    timeout: 20000,
  });
  await q.fill("01.03.02");
  await expect(page).toHaveURL(
    (url) => url.searchParams.get("q") === "01.03.02",
    { timeout: 15000 },
  );
  await expect(page.locator('[data-program-code="01.03.02-01"]')).toBeVisible({
    timeout: 20000,
  });
  check();
  step = "open-bmstu";
  await page.locator('[data-program-code="01.03.02-01"] a').first().click();
  await expect(
    page.getByRole("heading", { name: "Содержание программы" }),
  ).toBeVisible({ timeout: 20000 });
  const text = await page.locator("main").innerText();
  assert.match(text, /Русский язык\s+от 46\s+Математика\s+от 46/);
  assert.match(
    text,
    /Один вариант на выбор\s+Физика\s+от 46\s+Информатика и ИКТ\s+от 46/,
  );
  const guide = modern
    ? "Доли рассчитаны по известным часам основной программы."
    : "Предметные категории определены автоматически по названиям дисциплин";
  assert.ok(text.includes(guide));
  info.workload_note = modern ? "known-hours" : "legacy-title-rules";
  // Compare facts independently of the mode-specific explanation and rounding.
  const sections = {};
  for (const selector of ["main > header h1", "main > dl", "#subjects"]) {
    const value = await page.locator(selector).innerText();
    assert.ok(value.trim());
    sections[selector] = tag(value);
  }
  // Match all content after accounting for *only* the documented changes
  // to scope. A pool capacity is not a guaranteed allocation to a profile.
  const scope =
    "Условия относятся к направлению. Применимость к конкретному профилю и форме обучения не подтверждена.";
  const allocation = "Число мест, выделенных программе, не подтверждено.";
  const places = await page.locator("#places").innerText();
  const admission = await page.locator("#admission").innerText();
  assert.equal(places.split(allocation).length - 1, modern ? 2 : 0);
  assert.equal(admission.split(scope).length - 1, modern ? 1 : 0);
  assert.ok(
    places.includes(
      modern
        ? "Область приёмного плана: предложение приёма."
        : "Места по строке приёмного плана этой программы.",
    ),
  );
  const label = modern ? "общий конкурс" : "по приёмному плану";
  const prefix = modern ? "Вместимость пула · " : "";
  for (const [funding, capacity] of [
    ["Бюджет", "34 места"],
    ["Платное", "18 мест"],
  ]) {
    const heading = page.locator("#places").getByRole("heading", {
      name: funding + " · " + label,
      exact: true,
    });
    await expect(heading.locator("..").locator("strong")).toHaveText(
      prefix + capacity,
    );
  }
  info.scope = modern ? "pool-and-direction" : "legacy-plan";
  const compact = (value) => value.replace(/\s+/g, " ").trim();
  const neutral = modern
    ? places
        .replaceAll(" · общий конкурс", " · по приёмному плану")
        .replaceAll("Вместимость пула · ", "")
        .replaceAll(allocation, "")
        .replace(
          "Область приёмного плана: предложение приёма.",
          "Места по строке приёмного плана этой программы.",
        )
    : places;
  sections["#places"] = tag(compact(neutral));
  sections["#admission"] = tag(compact(admission.replace(scope, "")));
  info.display = { places: tag(places), admission: tag(admission) };
  const metrics = await page
    .locator("#workload > div")
    .filter({ hasText: "академических часов основной программы" })
    .locator("strong")
    .allInnerTexts();
  assert.equal(metrics.length, 3);
  assert.ok(metrics.every((v) => v.trim().length > 0));
  sections.plan = tag(JSON.stringify(metrics));
  const links = await page
    .locator("main a[href^='https://']")
    .evaluateAll((anchors) => anchors.map((a) => a.href).sort());
  assert.ok(links.length);
  sections.sources = tag(JSON.stringify(links));
  info.facts = sections;
  info.path = new URL(page.url()).pathname;
  info.detail_sha256 = tag(text);
  check();
  await page.close();
}
const id = "nn-rpis-2025";
const corrected = "План!A62:CY72";
const finalNote = "В группе Б1.В.ДВ.03 доступен вариант из строки 72.";
const firstText = "Группа Б1.В.ДВ.01 начинается со строки 62.";
const secondText = "Сверьте все три группы по строкам 62–72.";
const storageKey = "andromeda:conflict:v1:" + id;
const edit = (p) => p.getByLabel("Публичное пояснение");
const userKey = (p) => p.locator('input[type="password"]');
const publish = (p) => button(p, "Опубликовать уточнение");
async function act(page, expected) {
  const wait = page.waitForResponse(
    (r) =>
      new URL(r.url()).pathname === "/api/v2/programs/" + id + "/publish" &&
      r.request().method() === "POST",
  );
  await publish(page).click();
  const res = await wait;
  assert.equal(res.status(), expected);
  if (expected === 409) {
    await expect(page.getByText(/Черновик устарел/)).toBeVisible({
      timeout: 15000,
    });
    await expect(publish(page)).toBeDisabled();
    await expect(page.getByText(/Изменения не сохранены/)).toBeVisible();
  } else {
    const body = await res.json();
    await expect(page.locator("[data-receipt]")).toHaveAttribute(
      "data-receipt",
      body.release_id,
      { timeout: 15000 },
    );
    // Successful publication closes the form. Reopen the current card
    // through the normal editor action before checking its new release.
    await load(page);
    await expect(page.locator("[data-release]")).toHaveAttribute(
      "data-release",
      body.release_id,
      { timeout: 15000 },
    );
    return body.release_id;
  }
}
async function load(p) {
  await button(p, "Загрузить карточку").click();
  await expect(edit(p)).toBeVisible({ timeout: 15000 });
}
async function restore(p, value) {
  await p.reload({ waitUntil: "domcontentloaded" });
  await load(p);
  await expect(userKey(p)).toHaveValue("");
  await button(p, "Вернуть черновик").click();
  await expect(edit(p)).toHaveValue(value);
  await expect(publish(p)).toBeDisabled();
  await expect(p.getByText(/Черновик устарел/)).toBeVisible();
}
async function share(c) {
  step = "profile-opt-in";
  const page = await c.newPage();
  let posts = 0;
  page.on("request", (req) => {
    if (
      new URL(req.url()).pathname === "/api/v1/prof-test/results" &&
      req.method() === "POST"
    )
      posts++;
  });
  await goto(page, "/discover");
  await page
    .getByRole("button", { name: /математик/i })
    .first()
    .click();
  await button(page, "Продолжить").click();
  await page.getByRole("button", { name: /Слушать и разбираться/ }).click();
  await button(page, "Продолжить").click();
  await page.getByRole("button", { name: /Готов попробовать всё/ }).click();
  await button(page, "Продолжить").click();
  const results = page.locator("#results-title");
  const tie = page.getByRole("button", { name: /Одинаково/ });
  for (let i = 0; i < 10; ++i) {
    await expect(tie.or(results).first()).toBeVisible({ timeout: 15000 });
    if (await results.isVisible()) break;
    await tie.click();
    await page
      .getByRole("button", { name: /Продолжить|Показать результат/ })
      .click();
  }
  await expect(results).toBeVisible({ timeout: 15000 });
  const create = button(page, "Создать ссылку на час");
  await expect(create).toBeVisible();
  assert.equal(posts, 0);
  await create.click();
  const saved = page.locator("#result-share-link");
  await expect(saved).toBeVisible({ timeout: 15000 });
  assert.equal(posts, 1);
  const link = await saved.inputValue();
  if (new URL(link).origin !== origin) throw Error("Unexpected result origin");
  const witness = await c.newPage();
  await witness.goto(link);
  await expect(
    witness.getByRole("heading", { name: "Сохранённый результат", level: 1 }),
  ).toBeVisible({ timeout: 15000 });
  await expect(witness.getByText(/Снимок по выпуску/)).toBeVisible();
  await witness.close();
  await page.close();
  check();
}
async function draft(c) {
  step = "conflict-one";
  const pair = await isolated();
  const x = await c.newPage(),
    y = await pair.newPage();
  for (const p of [x, y]) {
    await goto(p, "/editor?id=" + id);
    await load(p);
    await userKey(p).fill(role);
  }
  const initial = await x
    .locator("[data-release]")
    .getAttribute("data-release");
  await edit(y).fill(firstText);
  await x.getByLabel("Уточнённая координата источника").fill(corrected);
  await edit(x).fill("Проверьте блок выбора в строках 62–72.");
  const next = await act(x, 200);
  await act(y, 409);
  await button(y, "Сохранить в этой вкладке").click();
  await expect(button(y, "Удалить копию")).toBeVisible();
  await restore(y, firstText);
  check();
  step = "conflict-two";
  await button(y, "Правки сверены с новым выпуском").click();
  await userKey(y).fill(role);
  await edit(y).fill(secondText);
  await edit(x).fill(finalNote);
  const last = await act(x, 200);
  await act(y, 409);
  assert.equal(new Set([initial, next, last]).size, 3);
  info.releases = [initial, next, last];
  await expect(edit(y)).toHaveValue(secondText);
  await expect(button(y, "Сохранить в этой вкладке")).toHaveCount(0);
  const old = await y.evaluate(
    (k) => JSON.parse(sessionStorage.getItem(k)),
    storageKey,
  );
  assert.equal(old.note, firstText);
  assert.equal(old.base, initial);
  assert.ok(!JSON.stringify(old).includes(role));
  check();
  step = "replace-manual-copy";
  const replace = button(y, "Заменить сохранённую копию");
  y.once("dialog", (dialog) => dialog.dismiss());
  await replace.click();
  await expect(edit(y)).toHaveValue(secondText);
  assert.deepEqual(
    await y.evaluate((k) => JSON.parse(sessionStorage.getItem(k)), storageKey),
    old,
  );
  y.once("dialog", (dialog) => dialog.accept());
  await replace.click();
  await expect(button(y, "Удалить копию")).toBeVisible();
  const put = await y.evaluate(
    (k) => JSON.parse(sessionStorage.getItem(k)),
    storageKey,
  );
  assert.equal(put.note, secondText);
  assert.equal(put.base, next);
  assert.ok(!JSON.stringify(put).includes(role));
  await restore(y, secondText);
  await button(y, "Сбросить правки").click();
  assert.equal(
    await y.evaluate((k) => sessionStorage.getItem(k), storageKey),
    null,
  );
  await expect(edit(y)).toHaveValue(finalNote);
  await pair.close();
  await x.close();
  check();
}
async function live(c) {
  step = "published-result";
  const page = await c.newPage();
  await goto(page, "/programs/cohort/" + id);
  await expect(page.getByText(finalNote, { exact: true })).toBeVisible({
    timeout: 15000,
  });
  await expect(
    page.getByText(corrected, { exact: false }).first(),
  ).toBeVisible();
  info.current = await page
    .locator("[data-release]")
    .getAttribute("data-release");
  assert.match(info.current, /^[0-9a-f-]{36}$/);
  if (mode === "start") assert.equal(info.current, info.releases.at(-1));
  info.published_sha256 = tag(finalNote);
  await page.close();
  check();
}
try {
  const c = await isolated();
  await legacyView(c);
  if (mode === "start") {
    await draft(c);
    await share(c);
  }
  if (modern) await live(c);
  await c.close();
  step = "verify";
  assert.equal(info.external, 0);
  assert.equal(info.pageErrors, 0);
  assert.equal(info.wrongMode, 0);
  assert.equal(info.badResponses.length, 0);
  assert.ok(info.api["v1.200"] > 0);
  if (mode === "start") assert.equal(info.api["v2.409"], 2);
  info.status = "PASS";
} catch (e) {
  info.status = "FAIL";
  info.failure = step;
  info.error_type = e.name;
  info.error_line = Number(
    String(e.stack).match(/switch-browser\.mjs:(\d+):/)?.[1] ?? 0,
  );
  process.exitCode = 1;
} finally {
  await browser.close();
  await writeFile(file, JSON.stringify(info, null, 2) + "\n", { flag: "wx" });
}
