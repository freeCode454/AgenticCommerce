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
    await dialog.getByLabel(create ? '管理员登录邮箱' : '受邀邮箱', { exact: true }).fill('employee@example.test')
    await dialog.getByLabel('设置密码').fill('offline-test-password')
    await dialog.getByRole('button', { name: create ? '创建并登录' : '加入并登录' }).click()
    await expect(page).toHaveURL(/\/dashboard$/)
    expect(h.writes.map(w => w.path)).toEqual([action, '/auth/login'])
    expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('offline-test-code')
    expect(await page.evaluate(() => JSON.stringify(sessionStorage))).not.toContain('offline-test-code')
    expect(h.requests.every(r => !r.query.toString().includes('offline-test-code'))).toBeTruthy()
  })
}

test('加入时不复用上次登录邮箱，完整邀请可粘贴，错误后清除密码，关闭后清除邀请码', async ({ page }) => {
  const h = await setup(page, { auth: false })
  await page.addInitScript(() => localStorage.setItem('remembered-email', 'admin@example.test'))
  h.handler = async (route, path) => {
    if (path !== '/workspace/activate') return false
    await route.fulfill({ status: 400, json: { detail: '邀请码无效' } })
    return true
  }
  await page.goto('/login')
  await expect(page.getByLabel('登录邮箱', { exact: true })).toHaveValue('admin@example.test')
  const join = page.getByRole('button', { name: '使用邀请码加入' })
  await join.click()
  const dialog = page.getByRole('dialog')
  const email = dialog.getByLabel('受邀邮箱', { exact: true })
  const code = dialog.getByLabel('邀请码', { exact: true })
  const password = dialog.getByLabel('设置密码')
  await expect(email).toBeEmpty()
  await email.evaluate((input) => {
    const clipboardData = new DataTransfer()
    clipboardData.setData('text/plain', '受邀邮箱：Member@example.test\r\n邀请码：offline_ABC-code\r\n使用邀请码加入')
    input.dispatchEvent(new ClipboardEvent('paste', { clipboardData, cancelable: true }))
  })
  await expect(email).toHaveValue('Member@example.test')
  await expect(code).toHaveValue('offline_ABC-code')
  await expect(password).toBeFocused()
  expect(h.writes).toHaveLength(0)
  const submit = dialog.getByRole('button', { name: '加入并登录' })
  await password.fill('密'.repeat(25))
  await submit.click()
  await expect(password).toHaveAttribute('aria-invalid', 'true')
  await expect(dialog).toContainText('超过 72 字节')
  expect(h.writes).toHaveLength(0)
  await password.fill('offline-password')
  await submit.click()
  await expect(dialog.getByRole('alert')).toContainText('请核对邀请中的邮箱')
  await expect(password).toBeEmpty()
  expect(h.writes.map(w => w.path)).toEqual(['/workspace/activate'])
  expect(h.writes[0].body.email).toBe('member@example.test')
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  await join.click()
  await expect(code).toBeEmpty()
  await expect(email).toBeEmpty()
  expect(page.url()).not.toContain('offline_ABC-code')
  expect(await page.evaluate(() => JSON.stringify([localStorage, sessionStorage]))).not.toContain('offline_ABC-code')
})

test('管理员在设置中生成邀请码，停用成员时必须交接商品', async ({ page }) => {
  const h = await setup(page)
  let copied = ''
  await page.exposeFunction('captureCopy', (text: string) => { copied = text })
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', { value: {
      writeText: (value: string) => (window as any).captureCopy(value),
    } })
  })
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
  await expect(page.getByRole('heading', { name: '品牌资源' })).toHaveCount(0)
  await expect(page.locator('a[download][href^="/brand/"]')).toHaveCount(0)
  await expect(page.getByRole('heading', { name: '服务状态' })).toBeVisible()
  await page.getByRole('button', { name: '邀请成员', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('成员姓名').fill('黄丽')
  const email = dialog.getByLabel('受邀邮箱')
  await email.fill('QA@example.test')
  await dialog.getByRole('button', { name: '生成邀请码' }).click()
  await expect(dialog.getByRole('alert')).toContainText('已加入本企业')
  expect(h.writes).toHaveLength(0)
  await email.fill('Third@example.test')
  await dialog.getByRole('button', { name: '生成邀请码' }).click()
  await expect(dialog).toContainText('offline-only')
  await dialog.getByRole('button', { name: '复制邀请信息' }).click()
  await expect(dialog.getByRole('status')).toContainText('已复制')
  expect(copied).toContain('受邀邮箱：third@example.test\n邀请码：offline-only')
  expect(copied).not.toContain('http')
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
  await expect(page.getByRole('heading', { name: /品牌资源|服务状态/ })).toHaveCount(0)
  expect(h.requests.some(r => r.path === '/system/status')).toBeFalsy()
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
