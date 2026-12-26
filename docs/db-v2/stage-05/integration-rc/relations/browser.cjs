// Run from the Product frontend with its pinned Playwright installation.
const { createRequire } = require('node:module')
const { readFileSync } = require('node:fs')
const { resolve } = require('node:path')
const { chromium } = createRequire(resolve('package.json'))('playwright')
const [base, key, role, manual] = JSON.parse(readFileSync(0, 'utf8'))

async function run() {
  const browser = await chromium.launch({ headless: !manual })
  try {
    const context = await browser.newContext({ serviceWorkers: 'block' })
    let external = 0
    await context.route('**/*', async route => {
      const request = route.request()
      if (new URL(request.url()).origin !== base) {
        external++
        return route.abort()
      }
      return route.continue({ headers: { ...request.headers(), 'X-Lab': key } })
    })
    const page = await context.newPage()
    page.setDefaultTimeout(manual ? 540000 : 8000)
    await page.goto(base)
    const editor = role === 'editor'
    const heading = editor ? 'На проверке' : 'Опубликовано'
    const click = name => page.getByRole('button', { name, exact: true }).click()
    if (!manual) {
      const deny = async () => {
        const forbidden = editor ? '/publish' : '/correct'
        const [response] = await Promise.all([
          page.waitForResponse(r => r.url() === base + forbidden),
          page.evaluate(action => {
            const form = document.createElement('form')
            form.method = 'post'
            form.action = action
            document.body.append(form)
            form.submit()
          }, forbidden),
        ])
        if (response.status() !== 403) throw Error('role check failed')
        await page.waitForURL(base + forbidden)
        await page.goto(base)

      }
      if (editor) {
        await page.getByLabel('Название совета').selectOption('north')
        await click('Создать совет')
        await page.getByLabel('Событие').selectOption('other')
        await click('Связать с событием')
        await page.getByLabel('Уточнённое событие').selectOption('day')
        await click('Исправить связь')
        await click('Передать на проверку')
        await page.getByRole('heading', { name: heading }).waitFor()
        await deny()
      } else {
        await deny()
        await page.getByText('Было в черновике — День науки', { exact: false }).waitFor()
        await page.getByText('Сейчас — Форум проектов', { exact: false }).waitFor()
        await click('Подтвердить и опубликовать')
      }
    }
    await page.getByRole('heading', { name: heading }).waitFor()
    if (!manual && !editor) {
      await page.getByText('Форум проектов → Совет Севера → Учебный вуз').waitFor()
    }
    if (external) throw Error('non-local request')
    if (manual) await page.waitForEvent('close', { timeout: 50000 })
    console.log(JSON.stringify({ chromium: browser.version(), external, denied: manual ? null : 403 }))
  } finally {
    await browser.close()
  }
}
run().catch(error => {
  console.error(error.name, error.message.split('\n')[0])
  process.exitCode = 1
})
