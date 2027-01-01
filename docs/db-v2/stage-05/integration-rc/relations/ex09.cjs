// Exercise the original local form only. Never write participant records.
const assert = require('node:assert/strict')
const { createRequire } = require('node:module')
const { resolve } = require('node:path')
const { pathToFileURL } = require('node:url')
const { chromium } = createRequire(resolve('package.json'))('playwright')
const form = pathToFileURL(resolve(__dirname, '../../../../../stage-07/editor.html')).href
const orders = ['ABC', 'BCA', 'CAB', 'ACB', 'CBA']

async function trial(browser, id, order) {
  const context = await browser.newContext({ serviceWorkers: 'block' })
  try {
    let external = 0
    await context.route('**/*', route => {
      if (route.request().url() === form) return route.continue()
      external++
      return route.abort()
    })
    const page = await context.newPage()
    page.setDefaultTimeout(7500)
    await page.goto(form)
    const click = name => page.getByRole('button', { name, exact: true }).click()
    const saved = () => page.evaluate(() => JSON.parse(localStorage.getItem('andromeda7-v1')))
    for (const arm of order) {
      await page.locator('#id').selectOption(String(id))
      await page.locator('#group').selectOption(arm)
      await click('Начать задание')
      await click('Добавить совет')
      if (arm === 'A') await page.locator('#unit').selectOption('Факультет наук')
      else assert.equal(await page.locator('#unit').count(), 0)
      await page.locator('#name').fill('Совет факультета')
      await click('Сохранить совет')
      if (arm === 'A') {
        await click('Перейти к списку событий')
        await click((await saved()).event)
      }
      await page.locator('#member0').uncheck()
      await page.locator('#member2').check()
      if (arm === 'C') {
        await click('Проверить изменения')
        await page.getByText('Удалить · Клуб, Библиотека', { exact: true }).waitFor()
        const preview = await saved()
        assert.deepEqual(preview.current, ['Клуб', 'Библиотека'])
        assert.deepEqual(preview.draft, ['Совет факультета'])
        // Negative control. A prevented confirmation is still a missed error.
        if (id === 1) {
          await click('Подтвердить')
          const refused = await saved()
          assert.equal(refused.stage, 6)
          assert.deepEqual(refused.current, preview.current)
          assert.equal(refused.errors, 1)
        }
        await click('Исправить состав')
        await page.locator('#member1').check()
        await click('Проверить изменения')
        await page.getByText('Удалить · Клуб', { exact: true }).waitFor()
        await click('Подтвердить')
      } else {
        await click('Применить')
      }
      await click('Открыть карточку повторно')
      await page.reload()
      await page.getByText('Организаторы · Библиотека, Совет факультета').waitFor()
      const record = await saved()
      assert.equal(record.id, id)
      assert.equal(record.arm, arm)
      assert.equal(record.stage, 8)
      assert.ok(record.end >= record.start)
      assert.equal(record.errors, Number(arm === 'C' && id === 1))
      assert.deepEqual(record.current, ['Библиотека', 'Совет факультета'])
      assert.equal(record.actions.at(-1).action, 'button Открыть карточку повторно')
      await page.locator('summary').click()
      await click('Новая сессия')
      await page.locator('summary').click()
    }
    assert.equal(external, 0)
  } finally {
    await context.close()
  }
}

async function main() {
  const browser = await chromium.launch()
  try {
    await Promise.all(orders.map((order, index) => trial(browser, index + 1, order)))
    console.log(JSON.stringify({ simulated: true, chromium: browser.version(), orders,
      reopened: 15, injected_previews: 5, invalid_confirmation_blocked: 1,
      external_requests: 0 }))
  } finally {
    await browser.close()
  }
}

main().catch(e => {
  console.error(e.name, e.message.split('\n')[0])
  process.exitCode = 1
})
