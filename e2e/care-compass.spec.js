import { test, expect, chromium } from '@playwright/test'
import fs from 'node:fs/promises'
import path from 'node:path'

const diagnostics = []
const demoLogin = {
  user: process.env.CARECOMPASS_E2E_USER,
  password: process.env.CARECOMPASS_E2E_PASSWORD,
}
const dashboardTableNames = [
  'hospitals', 'patients', 'nurses', 'resilience_alerts', 'therapy_episodes',
  'therapy_sessions', 'nurse_patient_assignment', 'intervention_cases', 'risk_register',
]
const dashboardTableStatuses = new Map()
let resolveDashboardReads
const dashboardReadsReady = new Promise(resolve => { resolveDashboardReads = resolve })
let browser
let page
let current
const requestStarted = new WeakMap()

function markDashboardRead(table, status) {
  dashboardTableStatuses.set(table, status)
  if (dashboardTableNames.every(name => dashboardTableStatuses.has(name))) resolveDashboardReads()
}

test.beforeAll(async () => {
  if (!demoLogin.user || !demoLogin.password) {
    throw new Error('Set CARECOMPASS_E2E_USER and CARECOMPASS_E2E_PASSWORD to a local synthetic test account before running E2E tests.')
  }
  browser = await chromium.launch({ executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE })
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 } })
  page = await context.newPage()
  page.setDefaultTimeout(30000)
  current = { test: 'suite setup and login', consoleErrors: [], pageErrors: [], failedRequests: [], apiResponses: [], apiErrors: [], httpErrors: [] }
  diagnostics.push(current)
  page.on('request', request => requestStarted.set(request, Date.now()))
  page.on('console', message => {
    if (message.type() === 'error') current?.consoleErrors.push(message.text())
  })
  page.on('pageerror', error => current?.pageErrors.push(error.message))
  page.on('requestfailed', request => current?.failedRequests.push({
    url: request.url(),
    error: request.failure()?.errorText,
    durationMs: Date.now() - (requestStarted.get(request) ?? Date.now()),
  }))
  page.on('requestfailed', request => {
    const url = new URL(request.url())
    const match = url.pathname.match(/^\/api\/data\/([^/]+)$/)
    if (match && dashboardTableNames.includes(match[1]) && url.searchParams.get('limit') === '50000') {
      markDashboardRead(match[1], 0)
    }
  })
  page.on('response', response => {
    if (response.status() >= 400) current?.httpErrors.push({ url: response.url(), status: response.status() })
    if (response.url().includes('/api/')) current?.apiResponses.push({
      url: response.url(),
      status: response.status(),
      durationMs: Date.now() - (requestStarted.get(response.request()) ?? Date.now()),
    })
    if (response.url().includes('/api/') && response.status() >= 400) current?.apiErrors.push({ url: response.url(), status: response.status() })
  })
  page.on('requestfinished', request => {
    const url = new URL(request.url())
    const match = url.pathname.match(/^\/api\/data\/([^/]+)$/)
    if (match && dashboardTableNames.includes(match[1]) && url.searchParams.get('limit') === '50000') {
      request.response().then(response => markDashboardRead(match[1], response?.status() ?? 0))
    }
  })
  try {
    await page.goto('/', { waitUntil: 'domcontentloaded' })
    await expect(page.getByRole('heading', { name: 'Care Compass' })).toBeVisible()
    await page.getByLabel('Email address or employee ID').fill(demoLogin.user)
    await page.getByLabel('Password').fill(demoLogin.password)
    await page.locator('form.login-card button[type="submit"]').click({ force: true, timeout: 30000 })
    await expect(page.locator('.shell')).toBeVisible({ timeout: 60000 })
  } catch (error) {
    current.failed = error.message
    await fs.mkdir(path.resolve('test-results'), { recursive: true })
    await fs.writeFile(path.resolve('test-results', 'diagnostics.json'), JSON.stringify(diagnostics, null, 2))
    throw error
  }
})

test.beforeEach(async ({}, testInfo) => {
  current = { test: testInfo.title, consoleErrors: [], pageErrors: [], failedRequests: [], apiResponses: [], apiErrors: [], httpErrors: [] }
  diagnostics.push(current)
  if (await page.locator('#sarah-assistant-dialog').count()) {
    const closeSarah = page.locator('#sarah-assistant-dialog').getByRole('button', { name: 'Close Sarah AI Assistant' })
    if (await closeSarah.count()) await closeSarah.click()
  }
  if (await page.getByRole('button', { name: 'Close copilot' }).count()) await page.getByRole('button', { name: 'Close copilot' }).click()
  const home = page.getByRole('button', { name: 'Head Nurse Command', exact: true })
  if (await home.count()) await home.click()
})

test.afterEach(async ({}, testInfo) => {
  const dir = path.resolve('test-results', 'screenshots')
  await fs.mkdir(dir, { recursive: true })
  const name = testInfo.title.replace(/[^a-z0-9]+/gi, '-').replace(/^-|-$/g, '').toLowerCase()
  await page.screenshot({ path: path.join(dir, `${name}.png`), fullPage: false }).catch(() => {})
  if (testInfo.status !== testInfo.expectedStatus) {
    const entry = diagnostics.findLast(item => item.test === testInfo.title)
    if (entry) entry.failed = testInfo.error?.message || `status ${testInfo.status}`
  }
  await fs.writeFile(path.resolve('test-results', 'diagnostics.json'), JSON.stringify(diagnostics, null, 2))
})

test.afterAll(async () => { await browser?.close() })

test('authenticates with documented synthetic demo and renders dashboard', async () => {
  await dashboardReadsReady
  const failedReads = dashboardTableNames
    .map(name => ({ name, status: dashboardTableStatuses.get(name) }))
    .filter(read => read.status !== 200)
  expect(failedReads).toEqual([])
  await expect(page.getByRole('heading', { name: 'Head Nurse Command', exact: true })).toBeVisible()
  await expect(page.locator('.live')).toContainText('POSTGRES LIVE')
  await expect(page.locator('.data-notice').first()).toContainText('Live PostgreSQL data')
  await expect(page.getByText(/Emily Carter/).first()).toBeVisible()
  await expect(page.locator('body')).not.toContainText('Could not load')
})

test('patient command center loads and offers patient records', async () => {
  await page.getByRole('button', { name: /Patient Command Center/ }).click()
  await expect(page.getByRole('heading', { name: 'Patient Command Center', exact: true })).toBeVisible()
  await expect(page.locator('body')).toContainText(/patient/i)
  await expect(page.locator('.table-scroll tbody tr')).toHaveCount(100)
  await expect(page.getByRole('button', { name: 'Next records page' })).toBeEnabled()
})

test('nurse mobility page renders team directory', async () => {
  await page.getByRole('button', { name: /Nurse Mobility/ }).click()
  await expect(page.getByRole('heading', { name: 'Nurse Mobility', exact: true })).toBeVisible()
})

test('leave and coverage page renders without submitting a request', async () => {
  await page.getByRole('button', { name: /Leave & Coverage/ }).click()
  await expect(page.locator('body')).toContainText(/leave|coverage/i)
  await expect(page.getByRole('button', { name: /submit|request leave/i })).toHaveCount(0)
})

test('integrated agents dashboard exposes C1, C2, S3, S4, S5 and S6', async () => {
  await page.getByRole('button', { name: /Integrated Agents/ }).click()
  await expect(page.getByRole('heading', { name: 'Integrated Agent Workspace' })).toBeVisible()
  for (const id of ['C1', 'C2', 'S3', 'S4', 'S5', 'S6']) {
    await expect(page.getByRole('button', { name: `Open ${id}` })).toBeVisible()
  }
})

test('C1 routing form is present and remains unsubmitted', async () => {
  await page.getByRole('button', { name: /Integrated Agents/ }).click()
  await page.getByRole('button', { name: 'Open C1' }).click()
  await expect(page.getByRole('region', { name: 'C1 Router' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Route with C1' })).toBeDisabled()
})

test('C2 orchestration is visible and cannot run without a C1 handoff', async () => {
  await page.getByRole('button', { name: /Integrated Agents/ }).click()
  await page.getByRole('button', { name: 'Open C2' }).click()
  await expect(page.getByRole('region', { name: 'C2 Supervisor' })).toBeVisible()
  await expect(page.getByRole('button', { name: /Execute|Run C2/i })).toBeDisabled()
})

test('S3 geospatial form renders without requesting analysis', async () => {
  await page.getByRole('button', { name: /Integrated Agents/ }).click()
  await page.getByRole('button', { name: 'Open S3' }).click()
  await expect(page.getByRole('region', { name: /S3 Geospatial/ })).toBeVisible()
})

test('S4 resilience form renders without changing an alert', async () => {
  await page.getByRole('button', { name: /Integrated Agents/ }).click()
  await page.getByRole('button', { name: 'Open S4' }).click()
  await expect(page.getByRole('region', { name: /S4 Component Resilience/ })).toBeVisible()
})

test('S5 explanation form renders without submitting a query', async () => {
  await page.getByRole('button', { name: /Integrated Agents/ }).click()
  await page.getByRole('button', { name: 'Open S5' }).click()
  await expect(page.getByRole('region', { name: /S5 Explanation/ })).toBeVisible()
})

test('S6 recall form renders without submitting a query', async () => {
  await page.getByRole('button', { name: /Integrated Agents/ }).click()
  await page.getByRole('button', { name: 'Open S6' }).click()
  await expect(page.getByRole('region', { name: /S6 Recall/ })).toBeVisible()
})

test('Sarah assistant opens and lists H1 through H6 capabilities', async () => {
  await page.getByRole('button', { name: 'Open Sarah AI Assistant' }).click()
  await expect(page.getByRole('dialog', { name: 'Sarah AI Assistant' })).toBeVisible()
  const labels = ['H6 Nurse Assignment Agent', 'Patient Care Agent', 'H2 Adherence Agent', 'H3 Care Planning Agent', 'H4 Eligibility and Policy Agent', 'H5 Care Coordination Agent']
  for (const label of labels) await expect(page.getByRole('button', { name: new RegExp(label) })).toBeVisible()
})

test('H1 patient care workspace opens without submitting a patient action', async () => {
  await page.getByRole('button', { name: 'Open Sarah AI Assistant' }).click()
  await page.getByRole('button', { name: /Patient Care Agent/ }).click()
  await expect(page.locator('#sarah-assistant-dialog')).toContainText(/Patient Care|H1|assessment/i)
})

test('H2 adherence workspace opens without submitting a patient action', async () => {
  await page.getByRole('button', { name: 'Open Sarah AI Assistant' }).click()
  await page.getByRole('button', { name: /H2 Adherence Agent/ }).click()
  await expect(page.locator('#sarah-assistant-dialog')).toContainText(/adherence|H2/i)
})

test('H3 care planning workspace opens without saving a care plan', async () => {
  await page.getByRole('button', { name: 'Open Sarah AI Assistant' }).click()
  await page.getByRole('button', { name: /H3 Care Planning Agent/ }).click()
  await expect(page.locator('#sarah-assistant-dialog')).toContainText(/care plan|H3|planning/i)
})

test('H4 eligibility workspace opens without submitting a policy check', async () => {
  await page.getByRole('button', { name: 'Open Sarah AI Assistant' }).click()
  await page.getByRole('button', { name: /H4 Eligibility and Policy Agent/ }).click()
  await expect(page.locator('#sarah-assistant-dialog')).toContainText(/eligibility|policy|H4/i)
})

test('H5 coordination workspace opens without sending a proposal', async () => {
  await page.getByRole('button', { name: 'Open Sarah AI Assistant' }).click()
  await page.getByRole('button', { name: /H5 Care Coordination Agent/ }).click()
  await expect(page.locator('#sarah-assistant-dialog')).toContainText(/coordination|H5/i)
})

test('H6 nurse assignment workspace opens without approving an assignment', async () => {
  await page.getByRole('button', { name: 'Open Sarah AI Assistant' }).click()
  await page.getByRole('button', { name: /H6 Nurse Assignment Agent/ }).click()
  await expect(page.locator('#sarah-assistant-dialog')).toContainText(/nurse|assignment/i)
})

test('operations copilot chat opens and remains unsent', async () => {
  await page.getByRole('button', { name: 'Operations Copilot' }).click()
  await expect(page.getByLabel('Message Operations Copilot')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Send' })).toBeDisabled()
})

test('scenario dashboard access is role-gated for the available Head Nurse demo', async () => {
  await expect(page.getByRole('button', { name: /Leadership Dashboard/ })).toHaveCount(0)
  await expect(page.getByText(/Operational Scenarios/)).toHaveCount(0)
})

test('IoT device simulator route is available without sending an event', async () => {
  await page.goto('/iot-device')
  await expect(page.locator('body')).toContainText(/patient|device|help/i)
  await expect(page.getByRole('button', { name: /send|request help|notify nurse/i })).toBeVisible()
})

