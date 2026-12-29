import { test, expect } from '@playwright/test'
import { noOverflow, ready, setup, sku, task, report, copy } from './fixtures'

for (const create of [true, false]) {
  test(create ? '创建独立企业，登录后进入工作台' : '通过一次性邀请激活账号，不在网址或持久存储保留邀请码', async ({ page }) => {
    await page.setViewportSize({ width: 360, height: 720 })
    const h = await setup(page, { auth: false })
    const action = create ? '/workspace/register' : '/workspace/activate'
    h.handler = async (route, path) => {
      if (path === action) {
        await route.fulfill({ json: { data: null } })
        return true
      }
      if (path !== '/auth/login') return false
      await route.fulfill({ json: { data: { access_token: 'qa-token' } } })
      return true
    }
    await page.goto('/login')
    await page.getByRole('button', { name: create ? '创建企业工作空间' : '使用邀请码加入' }).click()
    const dialog = page.getByRole('dialog')
    await noOverflow(page)
    if (create) {
      await dialog.getByLabel('企业名称').fill('测试企业')
      await dialog.getByLabel('你的姓名').fill('张三')
    } else {
      await dialog.getByLabel('邀请码', { exact: true }).fill('offline-test-code')
    }
    await dialog.getByLabel('企业邮箱').fill('employee@example.test')
    await dialog.getByLabel('设置密码').fill('offline-test-password')
    await dialog.getByRole('button', { name: create ? '创建并登录' : '加入并登录' }).click()
    await expect(page).toHaveURL(/\/dashboard$/)
    expect(h.writes.map(w => w.path)).toEqual([action, '/auth/login'])
    expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('offline-test-code')
  })
}

test('管理员在设置中生成邀请码，停用成员时必须交接商品', async ({ page }) => {
  const h = await setup(page)
  h.handler = async (route, path) => {
    if (path === '/workspace/members' && route.request().method() === 'POST') {
      await route.fulfill({ json: { data: { code: 'offline-only', expires_at: '2030-04-20T08:00:00Z' } } })
      return true
    }
    if (path !== '/workspace/members/qa-member') return false
    await route.fulfill({ json: { data: { transferred: 1 } } })
    return true
  }
  await page.goto('/settings')
  await ready(page)
  await page.getByRole('button', { name: '邀请成员', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('成员姓名').fill('黄丽')
  await dialog.getByLabel('工作邮箱').fill('third@example.test')
  await dialog.getByRole('button', { name: '生成邀请码' }).click()
  await expect(dialog).toContainText('offline-only')
  await dialog.getByRole('button', { name: '完成' }).click()
  await expect(page.getByText('offline-only')).toHaveCount(0)
  await page.getByRole('button', { name: '停用', exact: true }).click()
  const confirm = dialog.getByRole('button', { name: '交接并停用' })
  await expect(confirm).toBeDisabled()
  await dialog.getByRole('combobox').selectOption('qa-user')
  await confirm.click()
  await expect(dialog).toHaveCount(0)
  expect(h.writes[1].body).toEqual({ action: 'disable', successor_id: 'qa-user' })
})

test('管理员给商品增加第二位负责人，筛选个人商品并查看历史任务', async ({ page }) => {
  const h = await setup(page)
  h.handler = async (route, path) => {
    if (path !== '/skus/sku-1/assignees') return false
    await route.fulfill({ json: { data: { id: 'sku-1' } } })
    return true
  }
  await page.goto('/skus')
  await ready(page)
  await page.getByLabel('我负责的').check()
  await expect.poll(() => h.requests.some(r => r.path === '/skus' && r.query.get('mine') === 'true')).toBeTruthy()
  await page.getByRole('button', { name: /分配负责人/ }).first().click()
  const dialog = page.getByRole('dialog')
  await dialog.getByRole('checkbox', { name: /王小明/ }).check()
  await dialog.getByRole('button', { name: '保存负责人' }).click()
  await expect(dialog).toHaveCount(0)
  expect(h.writes[0].body).toEqual({ assignee_ids: ['qa-user', 'qa-member'], previous_ids: ['qa-user'] })
  await page.getByRole('link', { name: /全部 2 次/ }).first().click()
  await expect(page).toHaveURL(/tasks\?sku_id=sku-1/)
  await ready(page)
  expect(h.requests.some(r => r.path === '/tasks' && r.query.get('sku_id') === 'sku-1')).toBeTruthy()
  await page.getByLabel('我负责的').check()
  await expect(page).toHaveURL(/mine=true/)
  await page.getByRole('button', { name: '清除筛选' }).click()
  await expect(page).toHaveURL(/\/tasks$/)
})

test('同企业非负责人能查看成果，不能操作其他成员的商品或审核', async ({ page }) => {
  const h = await setup(page, { role: 'operator' })
  h.handler = async (route, path) => {
    const data = path === '/skus'
      ? { items: [{ ...sku, assignee_ids: ['other'] }], total: 1 }
      : path === '/tasks/task-1'
        ? { task: { ...task, assignee_ids: ['other'] }, assets: [], copy, review_media_complete: true,
            compliance_report: { ...report, passed: 1, human_review: { decision: 'pending' } } }
        : null
    if (!data) return false
    await route.fulfill({ json: { data } })
    return true
  }
  await page.goto('/settings')
  await ready(page)
  await expect(page.getByRole('button', { name: /邀请成员|停用/ })).toHaveCount(0)
  await page.goto('/skus')
  await ready(page)
  await expect(page.getByRole('button', { name: /分配负责人|生成内容|编辑|删除/ })).toHaveCount(0)
  await page.getByRole('link', { name: /最近任务/ }).click()
  await page.getByRole('tab', { name: '审核' }).click()
  await expect(page.getByText(/你可以查看这件商品/)).toBeVisible()
  await expect(page.getByRole('button', { name: /批准交付|驳回交付/ })).toHaveCount(0)
  expect(h.writes).toHaveLength(0)
})

test('从企业产出跳转到本期待审核任务，保持时间和审核口径', async ({ page }) => {
  const h = await setup(page)
  await page.goto('/audit')
  await ready(page)
  await page.getByLabel('产出统计周期').selectOption('90')
  await expect(page.getByRole('heading', { name: '近 90 天的企业产出' })).toBeVisible()
  await page.getByRole('link', { name: '待人工审核 1 个任务' }).click()
  await expect(page).toHaveURL(/tasks\?days=90&outcome=waiting/)
  await ready(page)
  await expect(page.getByRole('link', { name: '查看审核' }).first()).toHaveAttribute('href', /\?tab=review$/)
  expect(h.requests.some(r => r.path === '/tasks' && r.query.get('days') === '90'
    && r.query.get('outcome') === 'waiting')).toBe(true)
  await page.getByRole('button', { name: '执行失败', exact: true }).click()
  await expect(page).toHaveURL(/tasks\?days=90&status=failed/)
  expect(h.writes).toHaveLength(0)
})

test('从审核结果直达该任务的交付清单，仅查询一次', async ({ page }) => {
  const h = await setup(page)
  h.handler = async (route, path) => {
    if (path !== '/packages/export') return false
    await route.fulfill({ json: { data: {
      task_id: task.id, copywriting: copy, media_assets: [], quality_audit: { score: 99, passed: 1 },
      download_block_reason: '媒体正在归档',
    } } })
    return true
  }
  await page.goto('/packages?task_id=task-1')
  await expect(page.getByRole('dialog', { name: '交付清单' })).toContainText('媒体正在归档')
  await expect(page).toHaveURL(/\/packages$/)
  expect(h.writes).toEqual([{ path: '/packages/export', body: { task_id: 'task-1' } }])
})
