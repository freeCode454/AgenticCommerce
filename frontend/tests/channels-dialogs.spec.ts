import { test, expect } from '@playwright/test'
import { copy, noOverflow, ready, report, setup, task } from './fixtures'

test('每处详情居中、可放大还原，手机全屏，关闭后焦点回到入口', async ({ page }) => {
  test.setTimeout(120000)
  const h = await setup(page)
  h.handler = async (r, path) => {
    if (path !== '/packages/export') return false
    await r.fulfill({ json: { data: { task_id: task.id, copywriting: copy, media_assets: [],
      quality_audit: report, platform: 'shopify', download_archive_url: null } } })
    return true
  }
  await page.emulateMedia({ reducedMotion: 'reduce' })
  for (const [url, selector] of [
    ['/workbench/task-1', '.node-button'], ['/batches', 'button:has-text("查看详情")'],
    ['/knowledge', 'button.table-title'], ['/audit', 'button:has-text("查看详情")'],
    ['/listings', 'button:has-text("查看记录")'], ['/packages', 'button:has-text("查看交付清单")'],
    ['/compliance', 'button:has-text("查看详情")'],
  ]) {
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(url)
    await ready(page)
    const trigger = page.locator('main').locator(selector).first()
    await trigger.click()
    const dialog = page.locator('dialog.dialog-detail[open]')
    await expect(dialog).toBeVisible()
    await expect(dialog.locator('.loading-state')).toHaveCount(0)
    await expect(dialog.getByRole('alert')).toHaveCount(0)
    const rect = (await dialog.boundingBox())!
    expect(Math.abs(rect.x * 2 + rect.width - 1440)).toBeLessThan(2)
    expect(Math.abs(rect.y * 2 + rect.height - 900)).toBeLessThan(2)
    await dialog.getByRole('button', { name: '放大窗口' }).click()
    await expect.poll(async () => (await dialog.boundingBox())!.width).toBeGreaterThan(rect.width)
    await dialog.getByRole('button', { name: '还原窗口' }).click()
    for (const [width, height] of [[1024, 800], [390, 844], [360, 740], [812, 375]]) {
      await page.setViewportSize({ width, height })
      if (width <= 700 || height <= 520) {
        await expect(dialog.getByRole('button', { name: '放大窗口' })).toHaveCount(0)
        expect((await dialog.boundingBox())!.width).toBe(width)
      }
      const body = dialog.locator('.dialog-body')
      expect(await body.evaluate(el => el.scrollWidth - el.clientWidth), url).toBeLessThanOrEqual(1)
      await body.evaluate(el => { el.scrollTop = el.scrollHeight })
      await expect(dialog.locator('.dialog-heading')).toBeInViewport()
      await noOverflow(page)
    }
    await page.keyboard.press('Escape')
    await expect(dialog).toHaveCount(0)
    await expect(trigger).toBeFocused()
  }
  expect(h.writes.map(w => w.path)).toEqual(['/packages/export'])
})

test('按平台筛选，单件任务使用所选渠道及对应视频比例，不重复提交', async ({ page }) => {
  const h = await setup(page)
  h.handler = async (r, path) => {
    if (path !== '/tasks' || r.request().method() !== 'POST') return false
    await r.fulfill({ json: { data: { task_id: task.id } } })
    return true
  }
  await page.goto('/tasks')
  await ready(page)
  await page.getByLabel('按平台筛选').selectOption('shopify')
  await expect.poll(() => h.requests.filter(r => r.path === '/tasks').at(-1)?.query.get('platform')).toBe('shopify')
  await page.getByRole('button', { name: '新建任务', exact: true }).click()
  const form = page.getByRole('dialog', { name: '开始一次新创作' })
  const channel = form.getByLabel('目标平台', { exact: true })
  await expect(channel).toHaveValue('shopify')
  await expect(form).toContainText('16:9 横屏')
  await channel.selectOption('tiktok')
  await expect(form).toContainText('9:16 竖屏')
  await form.getByRole('radio').first().check()
  expect(h.writes).toHaveLength(0)
  await form.getByRole('button', { name: '开始完整生成' }).click()
  await expect(page).toHaveURL(/workbench\/task-1/)
  expect(h.writes).toHaveLength(1)
  expect(h.writes[0].body.config.platform).toBe('tiktok')
})

test('批次与文案检查各自传递平台，手机导航居中分组', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 800 })
  const h = await setup(page)
  h.handler = async (r, path) => {
    if (r.request().method() !== 'POST' || !['/batches', '/compliance/check'].includes(path)) return false
    await r.fulfill({ json: { data: path === '/batches' ? { batch_id: 'batch-1' } : report } })
    return true
  }
  await page.goto('/batches')
  await ready(page)
  await page.getByRole('button', { name: '打开导航' }).click()
  const nav = page.locator('.sidebar-open')
  const rect = (await nav.boundingBox())!
  expect(Math.abs(rect.x * 2 + rect.width - 360)).toBeLessThan(2)
  expect(rect.y).toBeGreaterThan(0)
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '新建批次' }).click()
  const form = page.getByRole('dialog', { name: '创建批量任务' })
  await form.locator('#batch-name').fill('Independent store')
  await form.getByLabel('目标平台', { exact: true }).selectOption('shopify')
  await form.getByRole('checkbox').first().check()
  await form.getByRole('button', { name: /创建批次/ }).click()
  await expect(form).toBeHidden()
  expect(h.writes[0].body.config.platform).toBe('shopify')
  await page.goto('/compliance')
  await ready(page)
  await page.getByRole('button', { name: '检查一段文案' }).click()
  const review = page.getByRole('dialog', { name: '检查文案' })
  await review.getByLabel('目标平台', { exact: true }).selectOption('tiktok')
  await review.locator('#review-title').fill('Mug')
  await review.locator('#review-content').fill('Ceramic mug')
  await review.getByRole('button', { name: '开始检查' }).click()
  await expect(review).toBeHidden()
  expect(h.writes[1].body.target_platform).toBe('tiktok')
})
