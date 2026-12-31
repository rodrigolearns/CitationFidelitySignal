import { test, expect } from '@playwright/test'
import { AxeBuilder } from '@axe-core/playwright'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const download = pathToFileURL(resolve('../../docs/explorer.html')).href
const button = (page, name) => page.getByRole('button', { name, exact: true })

test('download works offline, including navigation, context and all five reviews', async ({ page }) => {
  const requests = []
  page.on('request', (request) => {
    if (request.url().startsWith('http')) requests.push(request.url())
  })
  await page.context().setOffline(true)
  await page.goto(download)
  await expect(page.getByText('Local graph')).toHaveCount(0)
  await expect(page.getByRole('region', { name: 'Model review' })).toHaveCount(0)
  await button(page, 'Highlights').click()
  await expect(page.locator('mark')).toHaveCount(0)
  await button(page, 'Highlights').click()
  await expect(page.locator('mark')).toHaveCount(3)
  await page.getByText('Chen et al., 2021', { exact: false }).last().click()
  await expect(page.getByRole('dialog')).toContainText('Fictional paper')
  await page.keyboard.press('Escape')
  await button(page, 'Oversimplified').click()
  await button(page, 'Reveal model review').click()
  await expect(page.getByRole('region', { name: 'Model review' })).toContainText(
    'Your call · Oversimplified',
  )
  for (let i = 1; i < 5; i++) {
    await button(page, 'Next example').click()
    await button(page, 'Reveal model review').click()
    if (i === 3) await expect(page.getByText('Where the model went wrong')).toBeVisible()
  }
  await expect(page.getByText('5 / 5 reviewed')).toBeVisible()
  await page.getByText('Run data').click()
  await expect(page.getByText('32.4% marked as revisions')).toBeVisible()
  await expect(page.locator('li').filter({ hasText: /^Support/ })).toContainText('172')
  await page.getByText('Method', { exact: true }).click()
  await page.getByText('Try five fictional examples').click()
  await expect(page.getByText('5 / 5 reviewed')).toBeVisible()
  await button(page, 'Reset reviews').click()
  await button(page, 'Reset all').click()
  await expect(page.getByText('0 / 5 reviewed')).toBeVisible()
  expect(requests).toEqual([])
})

test('assessment and archive meet automated accessibility checks', async ({ page }) => {
  for (const path of ['/', '/archive', '/method']) {
    await page.goto(path)
    await page.locator('h1').waitFor()
    const { violations } = await new AxeBuilder({ page })
      .withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'])
      .analyze()
    expect(violations.map((v) => [v.id, v.nodes.map((n) => [n.target, n.failureSummary])])).toEqual([])
  }
})

test('narrow screens retain every passage and action without sideways scroll', async ({ page }) => {
  await page.goto('/')
  const widthOfContent = () => page.evaluate(() => document.documentElement.scrollWidth)
  for (const width of [320, 375, 390, 680, 768, 1024, 1060, 1280, 1440]) {
    await page.setViewportSize({ width, height: 844 })
    await page.getByRole('heading', { name: 'Citation review' }).waitFor()
    expect(await widthOfContent()).toBeLessThanOrEqual(width)
  }
  await page.setViewportSize({ width: 320, height: 740 })
  await page.getByLabel('Choose an example').selectOption('3')
  await button(page, 'Supported').click()
  await button(page, 'Reveal model review').click()
  await expect(page.getByText('Where the model went wrong')).toBeVisible()
  expect(await widthOfContent()).toBe(320)
  await button(page, 'Next example').click()
  await expect(page.getByText('Where the model went wrong')).toHaveCount(0)
  for (const path of ['/archive', '/method']) {
    await page.goto(path)
    await page.locator('h1').waitFor()
    expect(await widthOfContent()).toBe(320)
  }
})
