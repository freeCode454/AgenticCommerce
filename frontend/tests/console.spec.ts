import { expect, test } from '@playwright/test'
import { noOverflow, ready, setup, sku, task } from './fixtures'

test('工作台只展示概览、最近任务和素材，批次从侧栏进入，失败只重载对应数据', async ({ page }) => {
  const h = await setup(page)
  let costAvailable = false
  h.handler = async (route, path) => {
    if (path === '/audit/costs' && !costAvailable) {
      await route.fulfill({ status: 503, json: { detail: '费用暂不可用' } })
      return true
    }
    if (path !== '/tasks') return false
    const items = ['completed', 'failed', 'retrying', 'pending', 'canceled'].map((status, i) => ({
      ...task, status, id: 'task-' + (i + 1),
    }))
    await route.fulfill({ json: { data: { items, total: 70 } } })
    return true
  }
  await page.goto('/dashboard')
  await ready(page)
  const main = page.getByRole('main')
  await expect(main.getByText('快捷操作')).toHaveCount(0)
  await expect(main.locator('a:not([href^="/workbench/"])')).toHaveCount(0)
  await expect(main.getByRole('button', { name: /新建|录入|刷新工作台/ })).toHaveCount(0)
  await expect(main.getByRole('link')).toHaveCount(5)
  await expect(page.locator('.sidebar a[href="/dashboard"]')).toHaveCount(1)
  await expect(page.locator('.sidebar a[href="/settings"]')).toHaveCount(0)
  await expect(page.locator('.metric-number').nth(1)).toHaveText(/70\s*项/)
  await expect(page.locator('.metric-number').last()).toHaveText('暂不可用')
  const summary = page.getByRole('region', { name: '最近任务的状态分布' })
  await expect(summary).toContainText('最近 5 条')
  await expect(summary.getByRole('listitem')).toHaveCount(5)
  await expect(summary.getByRole('listitem').filter({ hasText: '执行失败' })).toHaveText(/执行失败\s*1/)
  costAvailable = true
  const before = h.requests.length
  await page.getByRole('alert').getByRole('button', { name: '重新加载' }).click()
  await expect(page.locator('.metric-number').last()).toHaveText('$0.0120')
  expect(h.requests.slice(before).map(r => r.path)).toEqual(['/audit/costs'])
  await expect(main.getByRole('button', { name: '刷新工作台' })).toBeVisible()
  const asset = page.locator('.recent-gallery button').first()
  await asset.click()
  await expect(page.getByRole('dialog', { name: '素材预览' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(asset).toBeFocused()
  await page.locator('.sidebar').getByRole('link', { name: '批量任务' }).click()
  await page.getByRole('button', { name: '新建批次' }).click()
  await expect(page.getByRole('dialog', { name: '创建批量任务' })).toBeVisible()
  await page.keyboard.press('Escape')
  await expect(page).toHaveURL(/\/batches$/)
  expect(h.writes).toHaveLength(0)
})

test('工作台同时遇到权限限制和请求失败时只重试可恢复的请求', async ({ page }) => {
  const h = await setup(page)
  let available = false
  h.handler = async (route, path) => {
    if (path === '/audit/costs') {
      await route.fulfill({ status: 403, json: { detail: '无权访问' } })
      return true
    }
    if (path !== '/assets' || available) return false
    await route.fulfill({ status: 503, json: { detail: '素材暂不可用' } })
    return true
  }
  await page.goto('/dashboard')
  await ready(page)
  await expect(page.locator('.metric-number').last()).toHaveText('无查看权限')
  const before = h.requests.length
  available = true
  await page.getByRole('button', { name: '重新加载' }).click()
  await ready(page)
  await expect(page.locator('.recent-gallery button').first()).toBeVisible()
  expect(h.requests.slice(before).map(r => r.path)).toEqual(['/assets'])
  await expect(page.getByRole('button', { name: '重新加载' })).toHaveCount(0)
  await expect(page.getByRole('button', { name: '刷新工作台' })).toBeEnabled()
})

test('空工作台只引导当前一步，商品、任务和批次空列表各保留一个创建按钮', async ({ page }) => {
  const h = await setup(page, { mode: 'empty' })
  const main = page.getByRole('main')
  await page.goto('/dashboard')
  await ready(page)
  await expect(main.getByRole('link')).toHaveCount(1)
  await main.getByRole('link', { name: '录入第一个商品' }).click()
  await expect(page.getByRole('dialog', { name: '录入新商品' })).toBeVisible()
  await page.keyboard.press('Escape')
  await ready(page)
  await expect(main.getByRole('button', { name: /录入|创建/ })).toHaveCount(1)
  await page.getByLabel('搜索商品').fill('无匹配结果')
  await main.getByRole('button', { name: '清除筛选' }).click()
  await expect(page.getByLabel('搜索商品')).toHaveValue('')

  h.handler = async (route, path) => {
    if (path !== '/skus') return false
    await route.fulfill({ json: { data: { items: [sku], total: 1 } } })
    return true
  }
  await page.goto('/dashboard')
  await ready(page)
  await expect(main.getByRole('link')).toHaveCount(1)
  await main.getByRole('link', { name: '新建任务' }).click()
  await expect(page.getByRole('dialog', { name: '开始一次新创作' })).toBeVisible()
  await page.keyboard.press('Escape')
  await ready(page)
  await expect(main.getByRole('button', { name: /新建|创建/ })).toHaveCount(1)
  await main.getByRole('button', { name: '执行失败' }).click()
  await main.getByRole('button', { name: '清除筛选' }).click()
  await expect(main.getByRole('button', { name: '全部任务' })).toHaveAttribute('aria-pressed', 'true')
  await page.goto('/batches')
  await ready(page)
  await expect(main.getByRole('button', { name: /新建|创建/ })).toHaveCount(1)
  await main.getByRole('button', { name: '新建批次' }).click()
  await expect(page.getByRole('dialog', { name: '创建批量任务' })).toBeVisible()
  expect(h.writes).toHaveLength(0)
})

test('加载失败时保留唯一重试入口，恢复后可直接打开最近任务和关闭当前页导航', async ({ page }) => {
  const h = await setup(page, { mode: 'error' })
  await page.setViewportSize({ width: 360, height: 780 })
  const main = page.getByRole('main')
  for (const path of ['/skus', '/tasks', '/batches', '/assets', '/copies', '/knowledge', '/listings', '/settings', '/providers', '/dashboard']) {
    await page.goto(path)
    await ready(page)
    await expect(main.getByRole('button', { name: /刷新|重新加载|检查服务状态/ })).toHaveCount(1)
  }
  h.mode = 'full'
  await main.getByRole('button', { name: '重新加载' }).click()
  await ready(page)
  await page.getByRole('button', { name: '打开导航' }).click()
  await page.locator('.sidebar').getByRole('link', { name: '工作台', exact: true }).click()
  await expect(page.locator('.sidebar')).not.toHaveClass(/sidebar-open/)
  await main.locator('.recent-row').first().click()
  await expect(page).toHaveURL(/\/workbench\/task-1$/)
  expect(h.writes).toHaveLength(0)
})

test('桌面折叠侧栏和商品视图可记忆，卡片规格换行仍保持按钮对齐', async ({ page }) => {
  const h = await setup(page)
  h.handler = async (route, path) => {
    if (path !== '/skus') return false
    const items = [
      { ...sku, name: '商品一', specs: {} },
      { ...sku, id: 'sku-2', name: '商品二', specs: { 材质: '合金和牛津布'.repeat(10), 重量: '1kg' } },
    ]
    await route.fulfill({ json: { data: { items, total: 2 } } })
    return true
  }
  await page.goto('/skus')
  await ready(page)
  const actions = page.getByRole('button', { name: '生成内容' })
  const bounds = await actions.evaluateAll((nodes) => nodes.map((node) => node.getBoundingClientRect().y))
  expect(bounds).toHaveLength(2)
  expect(Math.abs(bounds[0] - bounds[1])).toBeLessThan(1)
  await page.getByRole('button', { name: '收起侧栏' }).click()
  await page.getByRole('button', { name: '列表视图' }).click()
  await page.reload()
  await ready(page)
  await expect(page.getByRole('button', { name: '展开侧栏' })).toBeVisible()
  await expect(page.getByRole('button', { name: '列表视图' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.sidebar .nav-active')).toHaveCSS('box-shadow', 'none')
  await page.setViewportSize({ width: 360, height: 800 })
  await noOverflow(page)
  await page.getByRole('button', { name: '打开导航' }).click()
  await expect(page.locator('.sidebar .nav-active span')).toHaveText('商品资料')
  await page.keyboard.press('Escape')
  await actions.first().click()
  const dialog = page.getByRole('dialog', { name: '开始一次新创作' })
  await expect(dialog.getByText(/可能产生模型费用/)).toBeInViewport()
  await expect(dialog.getByRole('button', { name: '开始完整生成' })).toBeEnabled()
  await dialog.getByRole('button', { name: '移除 商品一' }).click()
  await expect(dialog.getByRole('button', { name: '开始完整生成' })).toBeDisabled()
  expect(h.writes).toHaveLength(0)
})

test('任务状态按服务端筛选，窄屏保留状态，生成结果支持方向键和图片预览', async ({ page }) => {
  const h = await setup(page)
  await page.goto('/tasks')
  await ready(page)
  await page.getByRole('button', { name: '执行失败', exact: true }).click()
  await expect.poll(() => h.requests.filter(r => r.path === '/tasks').at(-1)?.query.get('status')).toBe('failed')
  await expect(page).toHaveURL(/status=failed/)
  await page.reload()
  await ready(page)
  await page.setViewportSize({ width: 375, height: 812 })
  await expect(page.getByLabel('任务状态', { exact: true })).toHaveValue('failed')
  await page.getByLabel('任务状态', { exact: true }).selectOption('')
  await expect(page.locator('main a[href="/workbench/task-1"]')).toHaveCount(1)
  await page.getByRole('link', { name: '打开工作台' }).click()
  await ready(page)
  await page.getByRole('tab', { name: '文案' }).focus()
  await page.keyboard.press('ArrowRight')
  await expect(page.getByRole('tab', { name: '图片' })).toHaveAttribute('aria-selected', 'true')
  await page.getByRole('tabpanel').getByRole('button', { name: '商品主图' }).click()
  await expect(page.getByRole('dialog', { name: '素材预览' })).toBeVisible()
  await page.keyboard.press('Escape')
  await page.getByRole('tab', { name: '图片' }).focus()
  await page.keyboard.press('End')
  await expect(page.getByRole('tab', { name: '审核' })).toBeFocused()
  await noOverflow(page)
  expect(h.writes).toHaveLength(0)
})

test('节点耗时按时长换算，缺失的用量和费用与真实零值分开显示', async ({ page }) => {
  const h = await setup(page)
  h.handler = async (route, path) => {
    if (path !== '/tasks/task-1/nodes') return false
    const items = [
      { id: 'start', node_name: 'orchestrator', status: 'success', elapsed_ms: 0, prompt_tokens: 0, completion_tokens: 0, cost: 0 },
      { id: 'copy', node_name: 'creative_planner', status: 'success', elapsed_ms: 1530 },
      { id: 'image', node_name: 'image_generator', status: 'success', elapsed_ms: 60000 },
      { id: 'video', node_name: 'video_generator', status: 'success', elapsed_ms: 125300, prompt_tokens: 31 },
      { id: 'review', node_name: 'quality_reviewer', status: 'failed' },
    ]
    await route.fulfill({ json: { code: 200, data: { items } } })
    return true
  }
  await page.setViewportSize({ width: 360, height: 800 })
  await page.goto('/workbench/task-1')
  await ready(page)
  const node = (name: string) => page.locator('.node-button').filter({ hasText: name })
  const drawer = page.getByRole('dialog')
  await expect(node('任务准备')).toContainText('0 毫秒')
  await expect(node('文案创作')).toContainText('1.5 秒')
  await expect(node('图片生成')).toContainText('1 分钟')
  await expect(node('视频生成')).toContainText('2 分 5.3 秒')
  await node('视频生成').click()
  await expect(drawer).toContainText('2 分 5.3 秒')
  await expect(drawer).toContainText('31 / 未记录')
  await expect(drawer).not.toContainText('USD')
  await noOverflow(page)
  await page.keyboard.press('Escape')
  await node('质量审核').click()
  await expect(drawer.locator('dd')).toHaveText(['未记录', '未记录 / 未记录', '未记录'])
  await page.keyboard.press('Escape')
  await node('任务准备').click()
  await expect(drawer.locator('dd')).toHaveText(['0 毫秒', '0 / 0', '$0.0000 USD'])
  expect(h.writes).toHaveLength(0)
})

test('选择商品时搜索回车和翻页均不提交任务，切换素材类型清除冲突的视角', async ({ page }) => {
  const h = await setup(page)
  await page.goto('/tasks?new=1')
  const dialog = page.getByRole('dialog', { name: '开始一次新创作' })
  await dialog.getByRole('radio').first().check()
  const search = dialog.getByLabel('搜索可选商品')
  await search.fill('find')
  await search.press('Enter')
  await expect(dialog.getByRole('radio').first()).toHaveAccessibleName(/find 1 /)
  await dialog.getByRole('button', { name: '下一页' }).click()
  await expect(dialog.getByRole('radio').first()).toHaveAccessibleName(/find 9 /)
  await page.keyboard.press('Escape')
  await page.goto('/assets?type=image')
  const type = page.getByLabel('素材类型')
  const view = page.getByLabel('素材视角')
  await expect(type).toHaveValue('image')
  await view.selectOption('scene')
  await type.selectOption('video')
  await expect(view).toHaveValue('')
  await expect.poll(() => h.requests.filter(r => r.path === '/assets').at(-1)?.query.get('type')).toBe('video')
  expect(h.requests.filter(r => r.path === '/assets').at(-1)?.query.get('sub_type')).toBeFalsy()
  expect(h.writes).toHaveLength(0)
})

test('窄屏审核列表可以直接进入关联任务，横屏和减少动画模式不会遮挡操作', async ({ page }) => {
  const h = await setup(page)
  await page.emulateMedia({ reducedMotion: 'reduce' })
  await page.setViewportSize({ width: 360, height: 780 })
  await page.goto('/compliance')
  await ready(page)
  const table = page.locator('.table-wrap')
  expect(await table.evaluate(el => el.scrollWidth <= el.clientWidth)).toBeTruthy()
  await page.getByRole('link', { name: '前往审核' }).click()
  await expect(page.getByRole('tab', { name: '审核' })).toHaveAttribute('aria-selected', 'true')
  await page.setViewportSize({ width: 812, height: 375 })
  await page.goto('/tasks?new=1')
  const dialog = page.getByRole('dialog', { name: '开始一次新创作' })
  await dialog.getByRole('radio').first().check()
  const submit = dialog.getByRole('button', { name: '开始完整生成' })
  await submit.focus()
  await expect(submit).toBeInViewport()
  await noOverflow(page)
  expect(h.writes).toHaveLength(0)
})
