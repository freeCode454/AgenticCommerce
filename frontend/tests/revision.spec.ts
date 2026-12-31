import { expect, test, type Page } from '@playwright/test'
import { assets, copy, noOverflow, ready, setup, task } from './fixtures'

async function open(page: Page, assigned = true, onlyVideo = false, unknown = false) {
  const h = await setup(page, { role: 'operator' })
  const targets = onlyVideo ? ['video'] : ['copy', 'title', 'description', 'main', 'scene', 'detail', 'video']
  const version = 'b'.repeat(64)
  const keys: string[] = []
  let release = () => {}
  const hold = new Promise<void>(resolve => { release = resolve })
  h.handler = async (route, path) => {
    if (path === '/tasks/task-1/revisions') {
      keys.push(route.request().headers()['idempotency-key'])
      if (keys.length === 1) {
        await hold
        await route.fulfill({ status: 503, json: { detail: '暂未确认，请重试' } })
      } else await route.fulfill({ json: { data: { task_id: 'task-2', status: 'pending' } } })
      return true
    }
    if (path === '/tasks/task-1' || path === '/tasks/task-2') {
      const child = path.endsWith('2')
      await route.fulfill({ json: { data: {
        task: child ? { ...task, id: 'task-2', config: { revision: { source_task_id: 'task-1', target: 'scene' } } }
          : { ...task, assignee_ids: assigned ? task.assignee_ids : [] },
        copy, assets, revision_options: { targets, source_version: version, confirm_video_resubmission: unknown },
      } } })
      return true
    }
    return false
  }
  await page.goto('/workbench/task-1')
  await ready(page)
  return { h, release, version, keys, dialog: page.getByRole('dialog'),
    trigger: page.getByRole('button', { name: '局部重做', exact: true }) }
}

test('只提交场景图，失败重试保留请求标识，新版本仅有两个节点且可返回原任务', async ({ page }) => {
  const { h, release, keys, trigger, dialog, version } = await open(page)
  await page.getByRole('tab', { name: '图片', exact: true }).click()
  await trigger.click()
  await expect(dialog.getByRole('button', { name: '图片', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await dialog.getByRole('button', { name: '场景图', exact: true }).click()
  await dialog.getByLabel('调整要求', { exact: false }).fill('  自然光  ')
  await dialog.getByRole('button', { name: '细节图', exact: true }).click()
  await expect(dialog.getByLabel('调整要求', { exact: false })).toHaveValue('')
  await dialog.getByRole('button', { name: '场景图', exact: true }).click()
  await expect(dialog).toContainText('生成 1 张图，再审核 1 次')
  await dialog.locator('.model-details summary').click()
  await expect(dialog).toContainText('qa-image')
  await expect(dialog).not.toContainText('qa-video')
  const submit = dialog.getByRole('button', { name: '重做场景图' })
  await submit.click()
  await expect(dialog.getByRole('button', { name: '正在提交…' })).toBeDisabled()
  await page.keyboard.press('Escape')
  await expect(dialog).toBeVisible()
  release()
  await expect(dialog.getByRole('alert')).toContainText('暂未确认')
  await submit.click()
  await expect(page).toHaveURL(/workbench\/task-2\?tab=images/)
  await expect(page.locator('.node-button')).toHaveCount(2)
  expect(keys[0]).toBeTruthy()
  expect(keys[1]).toBe(keys[0])
  expect(h.writes).toHaveLength(2)
  expect(h.writes[0].body).toEqual({ target: 'scene', instruction: '自然光', source_version: version })
  await page.locator('.node-button').first().click()
  await expect(dialog).toHaveAccessibleName('图片生成')
  await expect(dialog).toContainText('本次只重做场景图')
  await dialog.getByRole('button', { name: '下一个节点' }).click()
  await expect(dialog).toHaveAccessibleName('质量审核')
  await expect(dialog.getByRole('button', { name: '下一个节点' })).toBeDisabled()
  await page.keyboard.press('Escape')
  await page.getByRole('link', { name: '查看原任务' }).click()
  await expect(page.locator('.node-button')).toHaveCount(7)
})

test('标题原文安全显示，三个范围在 360px 下可用，取消不提交', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  const { h, dialog, trigger } = await open(page)
  await trigger.click()
  await dialog.getByLabel('改写范围').selectOption('title')
  await dialog.getByText('查看原文').click()
  await expect(dialog.locator('.original p')).toHaveText(copy.title)
  await expect(dialog.locator('.original img')).toHaveCount(0)
  for (const type of ['图片', '视频', '文案']) {
    await dialog.getByRole('button', { name: type, exact: true }).click()
    await expect(dialog).toContainText('不自动重试')
    expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBeTruthy()
    await noOverflow(page)
  }
  await page.keyboard.press('Escape')
  await expect(trigger).toBeFocused()
  expect(h.writes).toHaveLength(0)
})

test('非商品负责人无付费重做入口', async ({ page }) => {
  const { trigger } = await open(page, false)
  await expect(trigger).toHaveCount(0)
})

test('缺视频可以单独补做，其他范围不可选', async ({ page }) => {
  const { dialog, trigger } = await open(page, true, true)
  await trigger.click()
  await expect(dialog.getByRole('button', { name: '图片', exact: true })).toBeDisabled()
  await expect(dialog.getByRole('button', { name: '文案', exact: true })).toBeDisabled()
  await expect(dialog.getByRole('button', { name: '重做展示视频' })).toBeEnabled()
  await expect(dialog).toContainText('使用归档主图作为首帧')
})

test('上次视频状态不明时，确认厂商记录前无法再次提交', async ({ page }) => {
  const { dialog, trigger, h, release } = await open(page, true, true, true)
  await trigger.click()
  const submit = dialog.getByRole('button', { name: '重做展示视频' })
  await expect(submit).toBeDisabled()
  await dialog.getByRole('checkbox', { name: /上次视频可能仍在执行/ }).check()
  release()
  await submit.click()
  await expect(dialog.getByRole('alert')).toContainText('暂未确认')
  expect(h.writes[0].body.confirm_video_resubmission).toBe(true)
})

test('归档完成后自动开放局部重做，无需重新运行模型', async ({ page }) => {
  const h = await setup(page)
  let pending = true
  h.handler = async (route, path) => {
    if (path !== '/tasks/task-1') return false
    await route.fulfill({ json: { data: {
      task, copy, assets: [{ ...assets[0], archive_status: pending ? 'pending' : 'stored' }],
      revision_options: pending ? { targets: [], reason: '等待素材归档' }
        : { targets: ['copy'], source_version: 'a'.repeat(64) },
    } } })
    return true
  }
  await page.goto('/workbench/task-1')
  await expect(page.getByText(/等待素材归档/)).toBeVisible()
  await expect.poll(() => h.requests.filter(r => r.path === '/tasks/task-1').length).toBeGreaterThanOrEqual(2)
  pending = false
  await expect(page.getByRole('button', { name: '局部重做' })).toBeEnabled({ timeout: 12000 })
  expect(h.writes).toHaveLength(0)
})
