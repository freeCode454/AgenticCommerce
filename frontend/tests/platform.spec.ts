import { expect, test } from '@playwright/test'
import { noOverflow, setup } from './fixtures'

const updated = '2026-01-02T02:30:00.123456Z'
const company = {
  id: 'c'.repeat(32), name: '星海贸易', status: 'active', updated_at: updated, created_at: updated,
  member_count: 4, busy: false,
}

test('企业管理员不能通过链接或搜索进入平台管理', async ({ page }) => {
  const h = await setup(page)
  await page.goto('/platform')
  await expect(page.getByRole('heading', { name: '暂无访问权限' })).toBeVisible()
  await page.keyboard.press('Control+k')
  await page.getByRole('combobox').fill('企业管理')
  await expect(page.getByRole('option')).toHaveCount(0)
  expect(h.requests.some((r) => r.path.startsWith('/platform'))).toBeFalsy()
})

test('平台账号只访问企业概况和操作记录，变更需要理由并且只提交一次', async ({ page }) => {
  const h = await setup(page, { role: 'platform_admin' })
  let status = 'active'
  h.handler = async (route, path) => {
    if (path === '/platform/companies/' + company.id) {
      await new Promise((resolve) => setTimeout(resolve, 200))
      status = 'disabled'
      await route.fulfill({ json: { code: 200, data: null } })
    } else if (path === '/platform/companies') {
      const items = [{ ...company, status }, { ...company, id: 'd'.repeat(32), busy: true, name: '另一企业' }]
      await route.fulfill({ json: { code: 200, data: { items, total: 2 } } })
    } else if (path === '/platform/logs') {
      const entry = { id: '1', action: '暂停企业', name: company.name, company_id: company.id,
        operator: '平台管理员', operator_id: 'u'.repeat(32), created_at: updated, reason: '客户主动申请' }
      await route.fulfill({ json: { code: 200, data: { items: [entry], total: 1 } } })
    } else return false
    return true
  }
  await page.goto('/skus')
  await expect(page).toHaveURL(/\/platform$/)
  await expect(page.getByRole('heading', { level: 1 })).toHaveText('企业管理')
  await expect(page.getByRole('link', { name: /商品资料|模型服务|工作空间设置/ })).toHaveCount(0)
  await expect(page.getByRole('article').last().getByRole('button')).toBeDisabled()
  const suspend = page.getByRole('article').first().getByRole('button')
  await suspend.click()
  await page.keyboard.press('Escape')
  await expect(suspend).toBeFocused()
  await suspend.click()
  const confirm = page.getByRole('button', { name: '确认暂停访问' })
  await expect(confirm).toBeDisabled()
  await page.getByLabel('操作原因').fill(' 客户主动申请 ')
  await confirm.dblclick()
  await expect(page.getByRole('button', { name: '恢复访问', exact: true })).toBeVisible()
  expect(h.writes).toEqual([{ path: '/platform/companies/' + company.id,
    body: { action: 'suspend', reason: '客户主动申请', expected_updated_at: updated } }])
  await page.getByRole('link', { name: '操作记录' }).click()
  await expect(page.getByText('客户主动申请')).toBeVisible()
  expect(h.requests.every((r) => r.path === '/auth/me' || r.path.startsWith('/platform/'))).toBeTruthy()
  await page.setViewportSize({ width: 360, height: 800 })
  await noOverflow(page)
})

test('平台列表可从失败重试，长企业名适配移动端，过期操作无法重复提交', async ({ page }) => {
  const h = await setup(page, { role: 'platform_admin' })
  let loaded = false
  h.handler = async (route, path) => {
    if (path === '/platform/companies' && !loaded) {
      loaded = true
      await route.fulfill({ status: 503, json: { detail: '服务暂不可用' } })
    } else if (path === '/platform/companies') {
      const items = [{ ...company, name: 'LongName'.repeat(16), status: 'disabled' }]
      await route.fulfill({ json: { code: 200, data: { items, total: 1 } } })
    } else if (path === '/platform/companies/' + company.id) {
      await route.fulfill({ status: 409, json: { detail: '企业状态已变化' } })
    } else return false
    return true
  }
  await page.goto('/platform')
  await page.getByRole('button', { name: '重新加载' }).click()
  await expect(page.getByRole('article')).toBeVisible()
  for (const width of [1440, 1024, 390, 360]) {
    await page.setViewportSize({ width, height: 850 })
    await noOverflow(page)
  }
  await page.getByRole('button', { name: '恢复访问' }).click()
  await page.getByLabel('操作原因').fill('核对完成')
  await page.getByRole('button', { name: '确认恢复访问' }).click()
  await expect(page.getByRole('dialog').getByRole('alert')).toContainText('企业状态已变化')
  await expect(page.getByRole('button', { name: '确认恢复访问' })).toHaveCount(0)
  await noOverflow(page)
})
