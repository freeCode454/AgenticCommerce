import { expect, test, type Page } from '@playwright/test'
import { assets, copy, noOverflow, ready, setup, sku, task } from './fixtures'

const base = '/skus/sku-1/versions'
const latest = { id: 't_task-1', task_id: task.id, at: task.create_time, restored: false, status: 'completed' }
const previous = { ...latest, id: 'h_before', reason: 'edit' }
const earlier = { ...latest, id: 't_older', task_id: 'older', status: 'failed' }
const fingerprint = 'a'.repeat(64)

async function open(page: Page, mode: 'normal' | 'readonly' | 'solo' | 'retry' | 'conflict' | 'empty' = 'normal') {
  const h = await setup(page, { role: 'operator' })
  const keys: string[] = []
  let selected = false, requests = 0
  h.handler = async (route, path) => {
    if (path === '/tasks/task-1' || path === '/tasks/task-2') {
      const child = path.endsWith('2')
      await route.fulfill({ json: { data: {
        task: child ? { ...task, id: 'task-2', status: 'review_required',
          config: { restored_from: { task_id: task.id, version_id: previous.id } } }
          : { ...task, assignee_ids: mode === 'readonly' ? [] : task.assignee_ids, is_selected: selected },
        copy, assets, review_media_complete: true,
      } } })
    } else if (path === base) {
      if (++requests === 1 && mode === 'retry') {
        await route.fulfill({ status: 503, json: { detail: '读取历史失败' } })
        return true
      }
      const n = Number(new URL(route.request().url()).searchParams.get('page'))
      const items = mode === 'empty' ? [] : mode === 'solo' ? [latest] : n === 1 ? [latest, previous] : [earlier]
      await route.fulfill({ json: { data: { items, pinned: [], page: n, page_size: 2,
        total: ['solo', 'empty'].includes(mode) ? items.length : 3,
        selected_task_id: selected ? task.id : null, selection_version: selected ? 1 : 0 } } })
    } else if (path === base + '/t_task-1/selection') {
      if (mode === 'conflict') {
        await route.fulfill({ status: 409, json: { detail: '同事已更改团队当前版本' } })
        return true
      }
      selected = route.request().postDataJSON().selected
      await route.fulfill({ json: { data: { selected_task_id: selected ? task.id : null } } })
    } else if (path === base + '/h_before/restore') {
      keys.push(route.request().headers()['idempotency-key'])
      if (keys.length === 1) await route.fulfill({ status: 503, json: { detail: '暂时无法确认结果' } })
      else await route.fulfill({ json: { data: { task_id: 'task-2' } } })
    } else if (path.startsWith(base + '/')) {
      const item = [latest, previous, earlier].find(v => path === base + '/' + v.id)!
      await route.fulfill({ json: { data: {
        ...item, fingerprint, can_select: item === latest,
        blocked: item === earlier ? '缺少归档素材' : null,
        review: item === latest ? { status: 'passed', passed: 1, decision: 'approved', score: 96 } : null,
        copy: item === latest ? copy : { ...copy, title: 'Old title ' + 'x'.repeat(250) },
        assets: item === earlier ? [] : assets.map(a => ({ ...a, file_id: a.type === 'image' ? 'same' : item.id })),
      } } })
    } else return false
    return true
  }
  await page.goto('/workbench/task-1')
  await ready(page)
  const trigger = page.getByRole('button', { name: '版本对比', exact: true })
  await trigger.click()
  const dialog = page.getByRole('dialog', { name: '版本对比', exact: true })
  return { h, keys, dialog, trigger }
}

test('手机端按字段显示差异，恶意文本不解析，可核对归档文件、加载旧版本', async ({ page }) => {
  await page.setViewportSize({ width: 360, height: 740 })
  const { dialog, h } = await open(page)
  await expect(dialog.locator('.comparison-row')).toHaveCount(4)
  await dialog.getByLabel('只看变化').check()
  await expect(dialog.locator('.comparison-row')).toHaveCount(1)
  await expect(dialog.locator('.copy-cell').last()).toContainText(copy.title)
  await expect(dialog.locator('mark')).toHaveCount(2)
  await expect(dialog.locator('img')).toHaveCount(0)
  await noOverflow(page)
  expect(await dialog.evaluate(el => el.scrollWidth <= el.clientWidth + 1)).toBe(true)
  await dialog.getByRole('button', { name: '图片与视频' }).click()
  await expect(dialog).toContainText('同一文件')
  await expect(dialog).toContainText('不同文件')
  await expect(dialog).toContainText('媒体暂时无法加载')
  await dialog.getByRole('button', { name: '加载更早版本' }).click()
  await dialog.getByLabel('选中版本', { exact: true }).selectOption(earlier.id)
  await expect(dialog).toContainText('缺少归档素材')
  await expect(dialog).toContainText('仅一版有记录')
  await expect(dialog.getByRole('button', { name: '恢复为副本' })).toHaveCount(0)
  await page.keyboard.press('Escape')
  await expect(dialog).toHaveCount(0)
  expect(h.writes).toHaveLength(0)
})

test('采用前确认，采用后刷新标记，允许显式取消', async ({ page }) => {
  const { h, dialog, trigger } = await open(page, 'solo')
  await expect(dialog).toContainText('目前只有一个版本')
  await dialog.getByRole('button', { name: '采用选中版本' }).click()
  await page.keyboard.press('Escape')
  await expect(dialog).toBeVisible()
  expect(h.writes).toHaveLength(0)
  await dialog.getByRole('button', { name: '采用选中版本' }).click()
  await page.getByRole('button', { name: '确认采用' }).click()
  await expect(page.locator('main .tag').filter({ hasText: '团队当前版本' })).toBeVisible()
  expect(h.writes[0].body).toEqual({ selected: true, selection_version: 0, fingerprint })
  await trigger.click()
  await dialog.getByRole('button', { name: '取消采用' }).click()
  await page.getByRole('button', { name: '确认取消采用' }).click()
  await expect(dialog).toHaveCount(0)
  expect(h.writes[1].body).toEqual({ selected: false, selection_version: 1, fingerprint })
})

test('交换后恢复编辑前留档，重试复用请求标识，副本仅有审核节点', async ({ page }) => {
  const { h, keys, dialog } = await open(page)
  await dialog.getByRole('button', { name: '交换两个版本' }).click()
  await expect(dialog.getByLabel('选中版本', { exact: true })).toHaveValue(previous.id)
  await expect(dialog.getByRole('button', { name: '采用选中版本' })).toHaveCount(0)
  for (let i = 0; i < 2; i++) {
    await dialog.getByRole('button', { name: '恢复为副本' }).click()
    await page.getByRole('button', { name: '确认恢复' }).click()
    if (!i) await expect(dialog.getByRole('alert')).toContainText('暂时无法确认结果')
  }
  await expect(page).toHaveURL(/workbench\/task-2\?tab=review/)
  await expect(page.locator('.node-button')).toHaveCount(1)
  await expect(page.getByText('副本待重新审核')).toBeVisible()
  await expect(page.getByRole('button', { name: '仅重审文案' })).toBeEnabled()
  await expect(page.getByRole('link', { name: '查看来源任务' })).toBeVisible()
  expect(keys[0]).toBeTruthy()
  expect(keys[1]).toBe(keys[0])
  expect(h.writes).toHaveLength(2)
  expect(h.writes[0].body).toEqual({ fingerprint })
})

test('团队选择冲突提示重新加载，不静默覆盖', async ({ page }) => {
  const { dialog, h } = await open(page, 'conflict')
  await dialog.getByRole('button', { name: '采用选中版本' }).click()
  await page.getByRole('button', { name: '确认采用' }).click()
  await expect(dialog.getByRole('alert')).toContainText('同事已更改')
  await dialog.getByRole('button', { name: '重新加载' }).click()
  await expect(dialog.locator('.comparison-row')).toHaveCount(4)
  expect(h.writes).toHaveLength(1)
})

test('未分配成员只能对比', async ({ page }) => {
  const { dialog } = await open(page, 'readonly')
  await expect(dialog).toContainText('仅商品负责人和企业管理员')
  await expect(dialog.getByRole('button', { name: /恢复为副本|采用选中版本/ })).toHaveCount(0)
})

test('历史加载失败后可重试', async ({ page }) => {
  const { dialog } = await open(page, 'retry')
  await dialog.getByRole('button', { name: '重新加载' }).click()
  await expect(dialog.locator('.comparison-row')).toHaveCount(4)
})

test('空历史没有虚构版本或操作', async ({ page }) => {
  const { dialog } = await open(page, 'empty')
  await expect(dialog).toContainText('还没有可对比的版本')
  await expect(dialog.getByRole('combobox')).toHaveCount(0)
})

test('修改商品资料可同次确认取消采用，关闭确认框保留输入', async ({ page }) => {
  const h = await setup(page, { role: 'operator' })
  h.handler = async (route, path) => {
    if (path === '/skus') {
      const item = { ...sku, selected_task_id: task.id, selection_version: 7 }
      await route.fulfill({ json: { data: { items: [item], total: 1, page: 1, page_size: 9 } } })
    } else if (path === '/skus/sku-1') {
      await route.fulfill({ json: { data: { id: sku.id } } })
    } else return false
    return true
  }
  await page.goto('/skus')
  await ready(page)
  await page.getByRole('button', { name: '编辑' + sku.name }).click()
  const save = page.getByRole('button', { name: '保存商品' })
  await page.locator('#sku-name').fill('更新名称')
  await save.click()
  await page.getByRole('button', { name: '确认更新' }).waitFor()
  await page.keyboard.press('Escape')
  expect(h.writes).toHaveLength(0)
  await expect(page.locator('#sku-name')).toHaveValue('更新名称')
  await save.click()
  await page.getByRole('button', { name: '确认更新' }).click()
  await expect(page.getByRole('dialog')).toHaveCount(0)
  expect(h.writes).toHaveLength(1)
  expect(h.writes[0].body).toMatchObject({ name: '更新名称', clear_selection_version: 7 })
})
