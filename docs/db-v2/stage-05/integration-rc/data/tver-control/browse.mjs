import { createRequire } from "node:module";
import { join } from "node:path";
import { writeFile } from "node:fs/promises";
import assert from "node:assert/strict";

const { chromium, expect } = createRequire(join(process.cwd(), "package.json"))("@playwright/test");
const [origin, out, release] = process.argv.slice(2);
assert.match(origin, /^http:\/\/127\.0\.0\.1:[0-9]+$/);
const browser = await chromium.launch({ headless: true });
const report = { pageErrors: 0, wrongOrigin: 0, checked: [], network: [] };
let step = "start";
try {
  const page = await browser.newPage({ viewport: { width: 1360, height: 900 }, locale: "ru-RU" });
  page.setDefaultTimeout(7500);
  page.on("pageerror", () => { report.pageErrors++; });
  await page.route("**/*", route => {
    const url = new URL(route.request().url());
    if (url.origin === origin) return route.continue();
    if (url.protocol === "http:" || url.protocol === "https:") report.wrongOrigin++;
    return route.abort();
  });
  page.on("response", response => {
    const path = new URL(response.url()).pathname;
    if (path.startsWith("/api/")) report.network.push({
      path, status: response.status(), mode: response.headers()["x-db-mode"],
      release: response.headers()["x-release-id"] === release,
    });
  });
  const image = name => page.screenshot({path: join(out,name+".png")});
  const cohort = y => page.locator('[data-cohort="tversu-ai-'+y+'"]');
  const first = page.locator("select").nth(0), second = page.locator("select").nth(1);
  step = "filters";
  await page.goto(origin+"/programs");
  await expect(cohort(2025)).toBeVisible();
  await first.selectOption("tversu");
  await second.selectOption("2026");
  await expect(cohort(2026)).toBeVisible();
  await expect(cohort(2025)).toHaveCount(0);
  report.checked.push(step);
  step = "comparison";
  for (const year of [2026,2025]) {
    await second.selectOption(String(year));
    await cohort(year).getByRole("button",{name:"Добавить в сравнение"}).click();
  }
  await page.getByRole("link",{name:/К сравнению/}).click();
  await expect(page.getByRole("heading",{name:"Сравнение программ",exact:true})).toBeVisible();
  await expect(page.locator("[data-release]")).toHaveCount(2);
  assert.equal(new Set(await page.locator("[data-release]").allTextContents()).size,1);
  await expect(page.getByText(/нет подтверждённых условий поступления/).first()).toBeVisible();
  await expect(page.getByText(/КЦП 33/).first()).toBeVisible();
  await expect(page.getByText(/Обучение по программе/)).toHaveCount(2);
  report.checked.push(step);
  await image(step);
  step = "entrance";
  await page.goto(origin+"/programs/cohort/tversu-ai-2026");
  await page.getByText("Предметы и минимумы", {exact:true}).click();
  const exams = page.locator("[data-admission='0']");
  await expect(exams.locator("table")).toHaveCount(2);
  for (const [subject, points] of [["Информатика и ИКТ","46"],["Физика","41"]]) {
    const rows = exams.getByRole("row").filter({hasText:subject});
    await expect(rows).toHaveCount(2);
    for(const row of await rows.all()) await expect(row.getByRole("cell").last()).toHaveText(points);
  }
  report.checked.push(step);
  await image(step);
  await expect(page.locator("legend").filter({hasText:"Элективные дисциплины по физической культуре и спорту"})).toHaveCount(1);
  await expect(page.locator("legend").filter({hasText:/Элективные дисциплины [12] · число вариантов неизвестно/})).toHaveCount(2);
  for (const code of ["Б1.О.ДВ.01","Б1.В.ДВ.01","Б1.В.ДВ.02"]) {
    await expect(page.getByText("Источник · с. 2 / " + code, {exact:true})).toBeVisible();
  }
  report.groupTitles=3;
  step="held-choice";
  const option=page.getByRole("checkbox",{name:/Адаптивная физическая культура/}).first();
  const response=page.waitForResponse(r=>new URL(r.url()).pathname.endsWith("/evaluate")&&r.request().method()==="POST");
  await option.check();
  const evaluated=await (await response).json();
  assert.equal(evaluated.release_id,release);
  assert.equal(evaluated.status,"unknown");
  await expect(page.locator("[data-ground]")).toHaveCount(0);
  report.checked.push(step);
  step="course-search";
  await page.getByLabel("Найти предмет").fill("История России");
  await expect(page.locator("summary").filter({hasText:"История России"}).first()).toBeVisible();
  report.checked.push(step);
  await image(step);
  step="phone";
  await page.setViewportSize({width:390,height:844});
  await page.goto(origin+"/programs/cohort/tversu-ai-2025");
  await expect(page.getByText(/нет подтверждённых условий поступления/).first()).toBeVisible();
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth+1));
  await image(step);
  report.checked.push(step);
  assert.equal(report.pageErrors,0);
  assert.equal(report.wrongOrigin,0);
  assert.ok(report.network.length>=6);
  assert.ok(report.network.every(r=>r.path.startsWith("/api/v2/programs")&&r.status===200&&r.mode==="db2"&&r.release));
  await writeFile(join(out,"steps.json"),JSON.stringify(report,null,2)+"\n");
} catch (error) {
  console.error("Stage",step);
  for (const ctx of browser.contexts()) for (const p of ctx.pages()) await p.screenshot({path:join(out,"failure.png")});
  throw error;
} finally {
  await browser.close();
}
