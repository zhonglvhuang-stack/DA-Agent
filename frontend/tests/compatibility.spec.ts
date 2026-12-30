import { expect, test } from '@playwright/test'
import { backend, button, link, recover } from './backend-fixtures'

test('画像与证据复用联合分布，区分源行号、零和缺失计数，复核时隐藏明细', async ({ page }) => {
  const fields = ['标记', '分类']
  const cells = [
    { values: ['有', '甲'], count: 3, sample_lines: [2, 5] },
    { values: ['无', '乙'], count: 0, sample_lines: [] },
  ]
  const api = await backend(page, async (route, path) => {
    const review = path.includes('/hold')
    const partial = path.includes('/partial')
    const status = review ? 'needs_review' : 'succeeded'
    const distribution = partial ? [...cells, { values: ['未知', '丙'], count: null, sample_lines: [-1] }] : cells
    const issues = [{ field: fields, issue: 'Check joint distribution of flag and category',
      evidence: '原文样例第一行\n原文样例第二行', description: '序列化 sample_lines', cells: distribution }]
    return route.fulfill({ json: path.endsWith('/result')
      ? { status, issues, result: { issues }, profile: { fields, rows: 3, issues, distribution } } : { status } })
  })
  const main = page.getByRole('main')
  const joint = page.getByRole('table', { name: '联合分布' })
  for (const id of ['joint', 'partial', 'hold']) {
    await recover(page, id)
    await page.getByRole('link', { name: '查看任务结果' }).click()
    await expect(button(page, '查看证据')).toHaveCount(1)
    await button(page, '查看证据').click()
    const dialog = page.getByRole('dialog')
    await expect(dialog).toContainText('字段联合分布')
    await expect(dialog).not.toContainText(/原文样例|sample_lines/)
    if (id === 'hold') {
      await expect(dialog).toContainText('待复核期间')
      await expect(joint).toHaveCount(0)
      await expect(dialog).not.toContainText('甲')
    } else {
      await expect(joint.locator('th')).toHaveText(['标记', '分类', '数量', '示例源行号'])
      await expect(joint.locator('tbody tr').first().locator('td')).toHaveText(['有', '甲', '3', '2、5'])
      await expect(joint.locator('tbody tr').nth(1).locator('td')).toHaveText(['无', '乙', '0', '—'])
      if (id === 'partial') {
        await expect(joint.locator('tbody tr').last().locator('td')).toHaveText(['未知', '丙', '—', '—'])
        await expect(dialog).not.toContainText('合计')
      } else await expect(dialog).toContainText('合计 3 行')
    }
    await button(page, '关闭证据详情').click()
    await link(page, '数据画像').click()
    if (id === 'hold') await expect(joint).toHaveCount(0)
    else await expect(joint).toBeVisible()
    await expect(main).not.toContainText(/原文样例|sample_lines/)
    await link(page, '工作台').click()
  }
  api.verify()
})

test('兼容任务中的 request.case_id、重复分区、A 与 B 的画像字段', async ({ page }) => {
  const issues = [{ issue: 'missing', field: '成绩', description: '有空值' }, { issue: 'duplicate', field: '编号' }]
  const api = await backend(page, async (route, path) => {
    if (!path.endsWith('/result')) return route.fulfill({ json: { status: 'succeeded' } })
    const other = path.includes('/wrong/')
    const b = path.includes('/sampleB/')
    return route.fulfill({ json: {
      request: { case_id: other ? 'demo_02' : 'demo_01' },
      profile: b ? { row_count: 80, columns: [{ name: '库存标记', null_count: 18 }] }
        : { rows: 4, fields: ['编号', '成绩'], missing: { 编号: 0, 成绩: 1 } },
      issues, result: { issues }, rounds: [{ plan: { tool: '拟检查', reason: '不显示规划依据' } }],
      executions: [{ tool: '规则检查', status: 'verified', elapsed_ms: 52, verification: { passed: true } }],
    } })
  })
  await recover(page, 'wrong')
  await expect(page.getByRole('alert')).toContainText('任务与当前案例不一致')
  await recover(page, 'good')
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await expect(button(page, '查看证据')).toHaveCount(2)
  await expect(page.getByLabel('筛选问题类型').locator('option')).toHaveText(['全部问题', '缺失值', '重复记录'])
  await button(page, '执行过程').click()
  await expect(page.locator('.history')).toContainText('拟检查')
  await expect(page.locator('.history')).toContainText('规则检查')
  await expect(page.locator('.history')).toContainText('验证通过')
  await link(page, '数据画像').click()
  await expect(page.getByRole('img', { name: /^字段缺失率/ })).toHaveAccessibleName(/成绩 25.0%/)
  await link(page, '工作台').click()
  await recover(page, 'sampleB')
  await page.getByRole('link', { name: '查看任务结果' }).waitFor()
  await link(page, '数据画像').click()
  await expect(page.getByRole('img', { name: /^字段缺失率/ })).toHaveAccessibleName(/库存标记 22\.5%/)
  api.verify()
})

test('A 的异常分数与原行对齐，预测标签不是评测真值', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { result: { scores: [0, .94], row_ids: [0, 'R5'], labels: [0, 1], threshold: .9, metrics: { f1: .71 } } }
    : { status: 'succeeded' } }))
  await recover(page, 'detect')
  await page.getByRole('link', { name: '查看任务结果' }).waitFor()
  await link(page, '算法实验').click()
  await expect(page.getByRole('img', { name: /^异常检测散点图/ })).toHaveAccessibleName(/row_id 0.*row_id R5 异常分数 0.94.*疑似异常/)
  await link(page, '实验评测').click()
  await expect(page.getByRole('main')).not.toContainText('0.71')
  api.verify()
})

test('目录外的历史案例需要显式切换并重新校验，只读查看，不开放新任务', async ({ page }) => {
  const api = await backend(page, async (route, path) => route.fulfill({ json: path.endsWith('/result')
    ? { request: { case_id: 'archive' }, issues: [{ issue: 'duplicate', field: '示例列' }] }
    : { status: 'succeeded' } }))
  await recover(page, 'past-job')
  await expect(page.getByRole('alert')).toContainText('当前案例不一致')
  await expect(page.getByRole('link', { name: '查看任务结果' })).toHaveCount(0)
  await button(page, '切换到原案例并重新查询').click()
  await expect(page.locator('#online-case')).toHaveValue('archive')
  await expect(page.getByText(/仅可查询历史任务/)).toBeVisible()
  await expect(button(page, '开始数据治理')).toBeDisabled()
  await page.getByRole('link', { name: '查看任务结果' }).click()
  await expect(page.getByRole('table', { name: '问题清单' })).toContainText('示例列')
  expect(api.calls.filter(c => c.endsWith('/past-job/result'))).toHaveLength(2)
  expect(api.calls.some(c => c.startsWith('POST'))).toBe(false)
  api.verify()
})
