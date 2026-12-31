import { chromium } from '@playwright/test'
import { resolve } from 'node:path'
import { pathToFileURL } from 'node:url'

const browser = await chromium.launch()
try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 940 }, deviceScaleFactor: 1.5 })
  await page.goto(pathToFileURL(resolve('../../docs/explorer.html')).href)
  await page.getByRole('heading', { name: 'Citation review' }).waitFor()
  await page.evaluate(() => document.fonts.ready)
  const capture = (name) => page.screenshot({ path: '../../docs/' + name + '.png', fullPage: true })
  await capture('review')
  await page.getByText('Run data').click()
  await page.getByRole('heading', { name: 'Run data' }).waitFor()
  await capture('run')
  await page.getByRole('link', { name: 'Review' }).click()
  await page.getByText('Cell migration').first().click()
  await page.getByRole('button', { name: 'Supported', exact: true }).click()
  await page.getByRole('button', { name: 'Reveal model review' }).click()
  await page.getByText('Where the model went wrong').waitFor()
  await page.setViewportSize({ width: 390, height: 844 })
  await capture('mobile')
} finally {
  await browser.close()
}
