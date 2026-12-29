import { test, expect } from '@playwright/test'
import { setup, ready, noOverflow } from './fixtures'

test('成员添加、复用密钥、切换并删除个人模型，全程不触发模型调用', async ({ page }) => {
  const h = await setup(page, { role: 'operator', mode: 'empty' })
  await page.setViewportSize({ width: 360, height: 800 })
  let saved = false
  let active = false
  const vendor = { service: 'dashscope', model: 'qwen3.8-flash', credential_source: 'stored', embedding_model: 'text-embedding-v4' }
  h.handler = async (route, path) => {
    if (!path.startsWith('/providers')) return false
    const method = route.request().method()
    expect(new URL(route.request().url()).searchParams.get('scope')).toBe('personal')
    if (method === 'POST') {
      expect(path).toBe('/providers')
      expect(route.request().postDataJSON()).toEqual({
        type: 'llm', config: vendor, name: vendor.model, is_default: 1, api_key: 'local-only-test',
      })
      saved = active = true
    } else if (method === 'PUT') active = !!route.request().postDataJSON().is_default
    else if (method === 'DELETE') saved = active = false
    const items = saved ? [{ id: 'mine', name: vendor.model, config: vendor, type: 'llm',
      has_key: true, key_status: 'encrypted', runtime_status: 'ready', is_default: Number(active) }] : []
    const effective = [
      { type: 'llm', source: active ? 'personal' : 'workspace', model: active ? vendor.model : 'shared-llm',
        service: 'dashscope', runtime_status: 'ready' },
      { type: 'image', source: 'none', runtime_status: 'missing_key' },
      { type: 'video', source: 'none', runtime_status: 'missing_key' },
    ]
    await route.fulfill({ json: { code: 200, data: { items, effective } } })
    return true
  }
  await page.goto('/providers')
  await ready(page)
  await expect(page.getByText('还没有个人模型')).toBeVisible()
  const add = page.getByRole('button', { name: '添加模型' })
  const dialog = page.getByRole('dialog', { name: '添加模型' })
  await add.click()
  await expect(dialog.getByLabel('向量模型 ID')).toBeHidden()
  await expect(dialog.getByLabel('凭据来源')).toHaveCount(0)
  const key = dialog.getByLabel('API Key', { exact: true })
  await key.fill('discard-on-switch')
  await dialog.getByLabel('服务商').selectOption('openai')
  await expect(key).toBeEmpty()
  await expect(dialog.getByLabel('模型 ID', { exact: true })).toHaveValue('gpt-4o-mini')
  await dialog.getByLabel('服务商').selectOption('dashscope')
  await key.fill('local-only-test')
  await noOverflow(page)
  await dialog.getByRole('button', { name: '添加模型', exact: true }).click()
  await expect(page.getByText('使用中')).toBeVisible()
  expect(await page.evaluate(() => JSON.stringify(localStorage))).not.toContain('local-only-test')
  await noOverflow(page)
  await add.click()
  await dialog.getByLabel('用途').selectOption('image')
  await dialog.getByLabel('密钥来源').selectOption('mine')
  await expect(key).toHaveCount(0)
  await page.keyboard.press('Escape')
  await page.getByRole('button', { name: '用企业默认' }).click()
  await expect(page.getByText('shared-llm')).toBeVisible()
  await page.getByRole('button', { name: '使用', exact: true }).click()
  await expect(page.getByText('使用中')).toBeVisible()
  await page.getByRole('button', { name: '删除个人模型' }).click()
  expect(h.writes).toHaveLength(3)
  await page.getByRole('button', { name: '删除模型', exact: true }).click()
  await expect(page.getByText('还没有个人模型')).toBeVisible()
  expect(h.writes.map(r => r.path)).toEqual(['/providers', '/providers/mine', '/providers/mine', '/providers/mine'])
})

test('成员提交前可查看个人与企业模型的分工', async ({ page }) => {
  const h = await setup(page, { role: 'operator' })
  await page.goto('/skus')
  await ready(page)
  await page.getByRole('button', { name: '生成内容' }).first().click()
  const dialog = page.getByRole('dialog', { name: '开始一次新创作' })
  await dialog.getByText(/本次模型.*个人与企业混用/).click()
  await expect(dialog).toContainText('个人 · OpenAI / qa-language')
  await expect(dialog).toContainText('企业 · 阿里云百炼 / qa-video')
  expect(h.writes).toHaveLength(0)
})
