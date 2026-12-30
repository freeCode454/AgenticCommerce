import { expect, test, type Page } from '@playwright/test'
import { setup, ready, noOverflow, task } from './fixtures'

const names = ['orchestrator', 'requirement_analyzer', 'creative_planner', 'visual_designer',
  'image_generator', 'video_generator', 'quality_reviewer']
const labels = ['任务准备', '需求分析', '文案创作', '视觉设计', '图片生成', '视频生成', '质量审核']
const rows = () => names.flatMap((node_name, i) => [
  { id: 'start-' + i, node_name, status: 'running', create_time: '2026-01-01T10:00:00Z',
    input_data: { sku_name: '商品-' + i, retry_count: 0 } },
  { id: 'end-' + i, node_name, status: 'success', create_time: '2026-01-01T10:00:02Z',
    elapsed_ms: 2000, input_data: { prompt: '提示词-' + i }, output_data: { title: '结果-' + i } },
])

async function workspace(page: Page, items: object[]) {
  const h = await setup(page, { role: 'operator' })
  h.handler = async (route, path) => {
    if (path !== '/tasks/task-1/nodes') return false
    await route.fulfill({ json: { code: 200, data: { items } } })
    return true
  }
  await page.goto('/workbench/task-1')
  await ready(page)
  const drawer = page.getByRole('dialog')
  const node = (i: number) => page.locator('.node-button').nth(i)
  const tab = (name: string) => drawer.getByRole('tab', { name, exact: true })
  return { h, drawer, node, tab }
}

test('七个节点分别展示时间线、合并后的输入、输出与原始事件，关闭后焦点回到入口', async ({ page }) => {
  const { h, drawer, node, tab } = await workspace(page, rows())
  for (const [i, title] of labels.entries()) {
    await node(i).click()
    await expect(drawer).toHaveAccessibleName(title)
    await expect(drawer.locator('.trace-timeline li')).toHaveCount(2)
    await expect(drawer).toContainText('开始执行')
    await expect(drawer).toContainText('执行完成')
    await tab('执行日志').press('ArrowRight')
    await expect(tab('输入')).toBeFocused()
    await expect(drawer).toContainText('商品-' + i)
    await expect(drawer).toContainText('提示词-' + i)
    await tab('输出').click()
    await expect(drawer).toContainText('结果-' + i)
    await tab('原始记录').click()
    const raw = JSON.parse(await drawer.locator('.trace-raw').innerText())
    expect(raw.events.map((r: { id: string }) => r.id)).toEqual(['start-' + i, 'end-' + i])
    await page.keyboard.press('Escape')
    await expect(node(i)).toBeFocused()
  }
  expect(h.writes).toHaveLength(0)
})

test('长输入安全渲染，可复制并保持标签切换节点，手机和桌面不横向溢出', async ({ page }) => {
  const unsafe = '<img src="x" onerror="alert(1)">'
  const prompt = '描述'.repeat(500) + 'A'.repeat(1600)
  let copied = ''
  await page.exposeFunction('saveCopy', (value: string) => { copied = value })
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', { value: {
      writeText: (text: string) => (window as Window & { saveCopy?: (s: string) => void }).saveCopy?.(text),
    } })
  })
  const { drawer, node, tab } = await workspace(page, [...rows().slice(0, 4), {
    id: 'plan', node_name: 'creative_planner', status: 'success',
    input_data: { messages: [{ role: 'user', content: JSON.stringify({ context: { description: prompt } }) }] },
    output_data: { title: unsafe },
  }])
  await node(2).click()
  await drawer.locator('.trace-summary').click()
  await expect(drawer).toContainText(unsafe)
  await expect(drawer.locator('img')).toHaveCount(0)
  await drawer.getByRole('button', { name: '复制' }).click()
  await expect(drawer).toContainText('已复制')
  expect(JSON.parse(copied).title).toBe(unsafe)
  const body = drawer.locator('.dialog-body')
  for (const width of [1440, 1024, 390, 360]) {
    await page.setViewportSize({ width, height: 760 })
    for (const name of ['原始记录', '输入']) {
      await tab(name).click()
      await expect(body).toContainText(prompt)
      expect(await body.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBeTruthy()
      await noOverflow(page)
    }
  }
  await body.evaluate(el => { el.scrollTop = el.scrollHeight })
  await expect.poll(() => body.evaluate(el => el.scrollTop)).toBeGreaterThan(0)
  await drawer.getByRole('button', { name: '上一个节点' }).click()
  await expect(drawer).toHaveAccessibleName('需求分析')
  await expect(tab('输入')).toHaveAttribute('aria-selected', 'true')
  await expect(drawer).toContainText('商品-1')
  await expect.poll(() => body.evaluate(el => el.scrollTop)).toBe(0)
  await drawer.getByRole('button', { name: '下一个节点' }).click()
  await expect(drawer).toHaveAccessibleName('文案创作')
})

test('合并视频轮询和失败事件，区分重试与过期复审，保留失败时的输入', async ({ page }) => {
  const image = { node_name: 'image_generator' }
  const video = { node_name: 'video_generator' }
  const { drawer, node, tab } = await workspace(page, [
    { ...image, id: 'i1', status: 'running', input_data: { prompt: '原图提示词' } },
    { ...image, id: 'i2', status: 'failed', output_data: { error_code: 'E_IMAGE', error_message: '生成失败详情' } },
    { ...image, id: 'i3', status: 'failed', output_data: { error_message: '生成失败' } },
    { ...image, id: 'i4', status: 'running' },
    { ...image, id: 'i5', status: 'success', output_data: { image_count: 3 } },
    { ...video, id: 'v1', status: 'running', create_time: '2026-01-01T10:00:00Z' },
    { ...video, id: 'v2', status: 'running', create_time: '2026-01-01T10:00:35Z' },
    { ...video, id: 'v3', status: 'success', elapsed_ms: 260, cost: 0, create_time: '2026-01-01T10:01:20Z',
      output_data: { meta: { billing_status: 'not_reported' } } },
    { node_name: 'quality_reviewer', id: 'q1', status: 'failed' },
    { node_name: 'copy_review', id: 'q2', status: 'success', output_data: { report_id: 'report-1', score: 93 } },
    { node_name: 'copy_review', id: 'q3', status: 'failed', output_data: { report_id: 'old', status: 'outdated' } },
  ])
  await page.setViewportSize({ width: 360, height: 730 })
  await node(4).click()
  const history = drawer.getByLabel('选择执行记录')
  await expect(history.locator('option')).toHaveCount(2)
  await expect(drawer).toContainText('已记录 3 张图片')
  await history.selectOption('i1')
  await expect(drawer).toContainText('生成失败详情')
  await expect(drawer.locator('.trace-timeline li')).toHaveCount(3)
  await tab('输入').click()
  await expect(drawer).toContainText('原图提示词')
  await page.keyboard.press('Escape')
  await expect(node(5)).toContainText('1 分 20 秒')
  await node(5).click()
  await expect(history).toHaveCount(0)
  await expect(drawer).toContainText('继续查询视频状态')
  await expect(drawer).toContainText('1 分 20 秒')
  await expect(drawer).toContainText('待核对')
  await expect(drawer).not.toContainText('USD')
  await drawer.getByRole('button', { name: '下一个节点' }).click()
  await expect(drawer).toContainText('文案复审通过')
  await expect(history).toHaveValue('q2')
  await history.selectOption('q3')
  await expect(drawer).toContainText('这次审核结果已失效')
  await noOverflow(page)
})

test('缺失的日志与尚未记录的输出有提示，刷新后原位显示实际结果', async ({ page }) => {
  const items: object[] = [{ id: 'start', node_name: 'orchestrator', status: 'success' }]
  const { h, drawer, node, tab } = await workspace(page, items)
  await node(2).click()
  await expect(drawer).toContainText('任务已结束，没有该节点的记录')
  await page.keyboard.press('Escape')
  await node(0).click()
  await tab('输入').click()
  await expect(drawer).toContainText('本次执行未保存输入')
  await tab('输出').click()
  await expect(drawer).toContainText('本次执行未保存输出')
  items[0] = { id: 'start', node_name: 'orchestrator', status: 'success', output_data: { sku_name: '最新记录' } }
  await drawer.getByRole('button', { name: '刷新节点记录' }).click()
  await expect(drawer).toContainText('最新记录')
  expect(h.writes).toHaveLength(0)
})

test('只有本轮输出能够预览对应素材，失效时能关闭预览并返回原位置', async ({ page }) => {
  const image = { node_name: 'image_generator', status: 'success', output_data: {
    assets: [{ url: '/qa-broken-image.png?[参数已隐藏]', sub_type: 'main' }],
  } }
  const { h, drawer, node, tab } = await workspace(page, [
    { ...image, id: 'old', input_data: { retry_count: 0 } },
    { ...image, id: 'current', input_data: { retry_count: 0 } },
    { id: 'video', node_name: 'video_generator', status: 'success', input_data: { retry_count: 1 },
      output_data: { sub_type: 'product_showcase', url: '/qa-broken-video.mp4' } },
  ])
  await node(4).click()
  await tab('输出').click()
  const preview = drawer.getByRole('button', { name: '预览商品主图' })
  await preview.click()
  const dialog = page.getByRole('dialog', { name: '素材预览' })
  await expect(dialog).toContainText('媒体暂时无法加载')
  await page.keyboard.press('Escape')
  await expect(preview).toBeFocused()
  await drawer.getByLabel('选择执行记录').selectOption('old')
  await expect(preview).toHaveCount(0)
  await drawer.getByRole('button', { name: '下一个节点' }).click()
  await expect(drawer).toContainText('展示视频')
  await expect(drawer.locator('.trace-preview')).toHaveCount(0)
  expect(h.writes).toHaveLength(0)
})

test('运行中保持当前标签，完成时自动显示结果，不混入另一次任务执行的记录', async ({ page }) => {
  const h = await setup(page, { status: 'running' })
  const run = { node_name: 'creative_planner', execution_id: 'current' }
  const items: object[] = [
    { ...run, id: 'first', status: 'running', input_data: { sku_name: '充电器' } },
    { ...run, id: 'other', execution_id: 'previous', status: 'success', output_data: { title: '旧结果' } },
  ]
  h.handler = async (route, path) => {
    if (path === '/tasks/task-1') {
      const data = { task: { ...task, status: h.status, current_node: run.node_name, execution_id: run.execution_id }, assets: [] }
      await route.fulfill({ json: { code: 200, data } })
    } else if (path === '/tasks/task-1/nodes') {
      await route.fulfill({ json: { code: 200, data: { items } } })
    } else return false
    return true
  }
  await page.goto('/workbench/task-1')
  await ready(page)
  await page.locator('.node-button').nth(2).click()
  const drawer = page.getByRole('dialog')
  const output = drawer.getByRole('tab', { name: '输出', exact: true })
  await output.click()
  await expect(drawer).toContainText('正在处理')
  await expect(drawer.getByLabel('选择执行记录')).toHaveCount(0)
  items.push({ ...run, id: 'last', status: 'success', output_data: { title: '新结果' } })
  h.status = 'completed'
  await expect(drawer).toContainText('新结果', { timeout: 12000 })
  await expect(output).toHaveAttribute('aria-selected', 'true')
  await expect(drawer).not.toContainText('旧结果')
  await expect(drawer.getByLabel('选择执行记录')).toHaveCount(0)
  expect(h.writes).toHaveLength(0)
})

test('需求报告分层阅读、复制纯文本，原始记录及后续节点保留报告', async ({ page }) => {
  const source = [
    '# 充电器需求分析', '', '支持多设备办公。', '', '## 1. 受众画像 (Target Audience)', '',
    '*   **核心人群**：商务人士', '*   **出行需求**：', '    *   **体积**：放进背包',
    '    *   **重量**：轻巧', '', '### SEO 关键词', '', '1. **100W charger**', '2. fast charger',
  ].join('\n')
  let copied = ''
  await page.exposeFunction('copyReport', (text: string) => { copied = text })
  await page.addInitScript(() => {
    Object.defineProperty(navigator, 'clipboard', { value: {
      writeText: (text: string) => (window as Window & { copyReport?: (s: string) => void }).copyReport?.(text),
    } })
  })
  const { drawer, node, tab, h } = await workspace(page, [
    { id: 'analysis', node_name: 'requirement_analyzer', status: 'success',
      output_data: { analysis_text: source, rag_source_count: 3, cost: 0 } },
    { id: 'copy', node_name: 'creative_planner', status: 'success', input_data: {
      messages: [{ role: 'user', content: JSON.stringify({ context: { requirement_analysis: source } }) }],
    } },
  ])
  await node(1).click()
  await expect(drawer.locator('.trace-summary')).not.toContainText('**')
  await drawer.locator('.trace-summary').click()
  const report = drawer.getByRole('article')
  await expect(report.getByRole('heading', { name: '充电器需求分析' })).toBeVisible()
  await expect(report.getByRole('heading', { name: /受众画像/ })).toContainText('Target Audience')
  await expect(report.locator('ul ul strong')).toHaveText(['体积', '重量'])
  await expect(report.locator('ol li')).toHaveText(['100W charger', 'fast charger'])
  await expect(report).not.toContainText('##')
  await expect(report).not.toContainText('**')
  await drawer.getByRole('button', { name: '复制报告' }).click()
  await expect(drawer).toContainText('已复制')
  expect(copied).toContain('• 出行需求：\n  • 体积：放进背包')
  expect(copied).toContain('1. 100W charger\n2. fast charger')
  expect(copied).not.toMatch(/\*\*|#|rag_source_count/)
  await drawer.getByText('查看分析参数').click()
  await expect(drawer.getByText('知识片段数量')).toBeVisible()
  await tab('原始记录').click()
  const raw = JSON.parse(await drawer.locator('.trace-raw').innerText())
  expect(raw.events[0].output_data.analysis_text).toBe(source)
  await drawer.getByRole('button', { name: '下一个节点' }).click()
  await tab('输入').click()
  await drawer.locator('summary').filter({ hasText: '需求分析' }).click()
  await expect(report.locator('ul ul strong')).toHaveText(['体积', '重量'])
  expect(h.writes).toHaveLength(0)
})

test('需求报告中的标签、外链和图片不执行，表格与长文本兼容手机', async ({ page }) => {
  const source = [
    '```markdown', '# 受众分析', '', '普通文字', '下一行', '',
    '<img src="/qa-test-marker" onerror="alert(1)">', '',
    '[外链](javascript:alert(1)) ![图片](/qa-test-marker)', '',
    '| 场景 | 人群 | 规格 | 备注 |', '|---|---|---|---|', '| 出行 | 商务 | 轻巧 | ' + 'X'.repeat(500) + ' |', '```',
  ].join('\n')
  const { drawer, node, tab } = await workspace(page, [
    { id: 'analysis', node_name: 'requirement_analyzer', status: 'success', output_data: { analysis_text: source } },
  ])
  await node(1).click()
  await tab('输出').click()
  const report = drawer.getByRole('article')
  await expect(report.getByRole('heading', { name: '受众分析' })).toBeVisible()
  await expect(report.locator('img,a,script')).toHaveCount(0)
  await expect(report).toContainText('<img src=')
  await expect(report.locator('th')).toHaveCount(4)
  for (const width of [1440, 1024, 390, 360]) {
    await page.setViewportSize({ width, height: 820 })
    await noOverflow(page)
    expect(await drawer.locator('.dialog-body').evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBeTruthy()
  }
})
