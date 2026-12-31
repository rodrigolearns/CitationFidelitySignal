import { test, expect } from '@playwright/test'

const base = 'http://127.0.0.1:8000/api/'
const citation = {
  source_id: '100',
  target_id: '101',
  reference_id: 'bib1',
  source_title: 'Learning after sleep',
  target_title: 'Retention in younger adults',
  context_count: 2,
  classification: 'OVERSIMPLIFY',
  second_round_summary: {
    failed_count: 1,
    skipped_count: 0,
    has_second_round: true,
    worst_category: 'SUPPORT',
    contexts_with_second_round: 1,
    total_contexts: 2,
    corrected_count: 1,
    confirmed_count: 0,
    accurate_count: 1,
    needs_review_count: 0,
    misrepresentation_count: 0,
  },
}
const detail = {
  source: { id: '100', title: citation.source_title },
  target: { id: '101', title: citation.target_title },
  second_round_summary: citation.second_round_summary,
  contexts: [
    {
      instance_id: 1,
      section: 'Discussion',
      context_text: 'First claim',
      classification: { category: 'OVERSIMPLIFY' },
      evidence_segments: [{ section: 'Results', similarity_score: 0.71, text: 'First passage' }],
      second_round: { determination: 'FAILED', category: null },
    },
    {
      instance_id: 2,
      section: 'Results',
      context_text: 'Second claim',
      classification: { category: 'NOT_SUBSTANTIATE' },
      second_round: { determination: 'CORRECTED', category: 'SUPPORT', failure_history: [{}] },
    },
  ],
}

test('live graph filters, individual failure status and reference-specific manual review', async ({
  page,
}) => {
  const writes = []
  const fixtures = {
    stats: { qualified_citations: 2, classified_citations: 2, total_contexts: 3 },
    citations: {
      citations: [
        citation,
        {
          ...citation,
          source_id: '102',
          source_title: 'Second article',
          classification: 'SUPPORT',
          second_round_summary: null,
        },
      ],
    },
    'problematic-papers': [],
    'citations/100/101?reference_id=bib1': detail,
  }
  await page.route(base + '**', (route) => {
    const request = route.request()
    const path = request.url().slice(base.length)
    if (request.method() === 'PUT') {
      writes.push([path, request.postData()])
      return route.fulfill({ json: { success: true } })
    }
    return route.fulfill({ json: fixtures[path] })
  })
  await page.goto('/graph')
  await expect(page.getByText('Second article')).toBeVisible()
  await page.getByLabel('Second pass').selectOption('failed_count')
  await expect(page.getByText('Second article')).toHaveCount(0)
  await expect(page.getByText('Check failed (1)')).toBeVisible()
  const review = page.getByLabel('Reviewed', { exact: true })
  await review.click()
  await expect(review).toBeChecked()
  await expect.poll(() => writes.length).toBe(1)
  await page.getByRole('link', { name: /Learning after sleep/ }).click()
  await expect(page.getByText('Check failed', { exact: true })).toBeVisible()
  await expect(page.getByText('First passage')).toBeVisible()
  await expect(page.getByText('1 earlier failed attempt')).toBeVisible()
  await page.getByLabel('Your classification').first().selectOption('SUPPORT')
  await page.getByLabel('Reviewer notes').first().fill('Check A & B')
  await page.getByRole('button', { name: 'Save review' }).first().click()
  await expect(page.getByText('Review saved')).toBeVisible()
  expect(writes).toEqual([
    ['citations/100/101/review-status?reviewed=true&reference_id=bib1', null],
    [
      'citations/100/101/review?instance_id=1&reference_id=bib1',
      '{"classification":"SUPPORT","comment":"Check A & B"}',
    ],
  ])
})

test('the two impact workflows require explicit confirmation before any POST', async ({ page }) => {
  const requests = []
  await page.route(base + '**', (route) => {
    const request = route.request()
    if (request.method() === 'POST') {
      requests.push([request.url(), request.headers()['x-confirm-provider-use']])
      return route.fulfill({ status: 502, json: { detail: 'Analysis failed' } })
    }
    if (request.url().endsWith('/health'))
      return route.fulfill({ json: { provider: 'deepseek', provider_configured: true } })
    return route.fulfill({
      json: {
        title: 'Example paper',
        problematic_citations: [],
        neo_impact_analysis: { synthesis: { executive_summary: 'Saved summary' } },
      },
    })
  })
  await page.goto('/problematic-paper/100')
  await page.getByText('Run citation analysis…').click()
  await page.getByText('Cancel').click()
  await page.getByText('By reference').click()
  await expect(page.getByText('Saved summary')).toBeVisible()
  await page.getByText('Run reference analysis…').click()
  expect(requests).toEqual([])
  await page.getByText('Confirm paid analysis').click()
  await expect(page.getByRole('alert')).toHaveText('Analysis failed')
  expect(requests).toEqual([[base + 'problematic-paper/100/neo-analyze', 'true']])
})

test('a stopped API leaves the examples available', async ({ page }) => {
  await page.route(base + '**', (route) => route.abort())
  await page.goto('/graph')
  await expect(page.getByRole('alert')).toContainText('start_backend.sh')
  await page.getByText('Open the examples').click()
  await expect(page.getByRole('heading', { name: 'Citation review' })).toBeVisible()
})

test('draft notes survive an analysis refresh and switching scopes', async ({ page }) => {
  let refreshed = false
  await page.route(base + '**', (route) => {
    const request = route.request()
    if (request.method() === 'POST') {
      refreshed = true
      return route.fulfill({ json: { success: true } })
    }
    if (request.url().endsWith('/health'))
      return route.fulfill({ json: { provider: 'deepseek', provider_configured: true } })
    return route.fulfill({
      json: {
        title: 'Example paper',
        problematic_citations: [],
        impact_analysis: refreshed ? { overall_classification: 'MINOR_CONCERN' } : null,
      },
    })
  })
  await page.goto('/problematic-paper/100')
  const notes = page.getByLabel('Reference review notes')
  await notes.fill('Read the methods')
  await page.getByText('By reference').click()
  await page.getByText('By citation').click()
  await page.getByText('Run citation analysis…').click()
  await page.getByText('Confirm paid analysis').click()
  await expect(page.getByText('MINOR_CONCERN')).toBeVisible()
  await expect(notes).toHaveValue('Read the methods')
  await expect(page.getByText('Unsaved changes')).toBeVisible()
})
