import { expect, test } from '@playwright/test'
import { backend, button, cases, link, recover, submit } from './backend-fixtures'
import { anomalyData } from '../src/utils/anomalies'
import { remoteSteps } from '../src/utils/flow'

test('一次启动连续执行，标记点、原行、箱线图和报告顺序一致', async ({ page }) => {
  await page.goto('/')
  await button(page, '开始数据治理').click()
  await page.getByText('预演完成').waitFor()
  const flow = page.getByRole('list', { name: '智能治理流程' })
  await expect(flow.locator('strong')).toHaveText(['数据诊断','异常检测','缺失补全','结果验证','生成报告'])
  await expect(flow.locator('small')).toHaveText(['18 行已诊断','2 行疑似异常','2 处已补全','已验证','可查看'])
  await page.getByRole('link',{name:'查看异常数据'}).click()
  await expect(page.getByLabel('异常数据概览')).toContainText('11.1%')
  const dots = page.getByRole('img',{name:/^异常记录散点图/}).locator('path[fill="#da4059"]')
  await expect(dots).toHaveCount(2)
  await dots.first().click()
  const drawer = page.getByRole('dialog')
  await expect(drawer).toContainText('样例行 6')
  await expect(drawer.locator('.highlight')).toContainText('1,680')
  await page.keyboard.press('Escape')
  await page.getByText(/观测值箱线图/).click()
  await expect(page.getByRole('img',{name:/^观测值箱线图/}).locator('svg')).toBeVisible()
  await link(page,'治理报告').click()
  await expect(page.locator('pre')).toContainText(/三、异常检测[\s\S]*6、15[\s\S]*四、缺失补全[\s\S]*五、结果验证/)
})

test('无缺失时跳过补全，报告不显示 NaN', async ({ page }) => {
  await page.route('**/samples/orders.json', route=>route.fulfill({json:{
    id:'orders',keyLabel:'编码',groupLabel:'组别',valueLabel:'数量',unit:'件',
    labeledOutliers:[],rows:[1,2,3,4].map(i=>['ID'+i,'A',1]),
  }}))
  await page.goto('/')
  await button(page,'开始数据治理').click()
  await page.getByText('预演完成').waitFor()
  await expect(page.getByRole('list',{name:'智能治理流程'})).toContainText('已跳过')
  await link(page,'治理报告').click()
  await expect(page.locator('pre')).toContainText('没有缺失值，已跳过补全')
  await expect(page.getByRole('region', { name: '综合治理摘要' }).locator('li').nth(2)).toContainText('已跳过')
  await expect(page.locator('pre')).not.toContainText('NaN')
})

test('一次确认生成同一任务的五阶段摘要，移动端查看报告与切换案例', async ({ page }) => {
  const requests: unknown[] = []
  const api = await backend(page, async (route, path) => {
    if (path === '/api/tasks') {
      requests.push(route.request().postDataJSON())
      return route.fulfill({ status: 202, json: { task_id: 'five' } })
    }
    const info = { status: 'succeeded', request: { mode: 'governance', case_id: 'demo_01' } }
    return route.fulfill({ json: path.endsWith('/result') ? {
      ...info, profile: { rows: 2, missing: { x: 1 } },
      executions: ['run_rule_checks', 'run_anomaly', 'run_completion'].map(tool =>
        ({ tool, status: 'verified', verification: { passed: true } })),
      anomaly: { points: [{ row_id: 0, score: 0.9, is_anomaly: true }, { row_id: 'r', score: 0.1, is_anomaly: false }] },
      completion: { imputed_cell_count: 1, cells: [{ row_id: 'r', field: 'x', before: null, after: 7 }] },
    } : info })
  }, false, [{ ...cases[0], modes: ['diagnose', 'anomaly', 'completion', 'governance'] }, cases[1]])
  await expect(page.locator('#online-goal')).toHaveValue('')
  await submit(page)
  const flow = page.getByRole('list', { name: '智能治理流程' })
  await expect(flow.locator('small')).toHaveText(['已执行', '已执行', '已执行', '缺失补全通过', '可查询报告'])
  await expect(flow).toContainText('标记 1 / 2 行')
  await expect(flow).toContainText('补全 1 处')
  await expect(page.getByRole('table', { name: '逐格补全明细' }).locator('tbody td')).toHaveText(['r', 'x', '缺失', '7'])
  await page.setViewportSize({ width: 375, height: 810 })
  const overflow = () => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(await overflow()).toBe(0)
  await flow.getByRole('button', { name: /生成报告/ }).click()
  await page.getByRole('link', { name: '打开治理报告' }).click()
  const summary = page.getByRole('region', { name: '综合治理摘要' })
  await expect(summary.locator('li')).toHaveCount(5)
  await expect(summary).toContainText('画像记录缺失 1 处')
  await expect(summary).toContainText('标记 1 / 2 行')
  await expect(summary).toContainText('补全 1 处')
  await expect(summary).toContainText('3 / 3 项通过')
  expect(await overflow()).toBe(0)
  await page.setViewportSize({ width: 1366, height: 920 })
  await link(page, '工作台').click()
  await page.locator('#online-case').selectOption('demo_02')
  await link(page, '治理报告').click()
  await expect(summary).toHaveCount(0)
  expect(requests).toEqual([{ case_id: 'demo_01', mode: 'governance', goal: expect.stringMatching(/先诊断.*标记异常.*补全.*验证.*报告/) }])
  api.verify()
})

test('阶段执行失败或验证标记冲突时不因返回过数据而显示通过', () => {
  const steps = remoteSteps([{ verified: true, completion: { imputed_cell_count: 1 } }, { verified: false }], '', 'complete', false, {
    execution: { plan: [], calls: [{ title: '补全', tool: 'run_completion', status: 'failed' }], verification: [] },
  })
  expect(steps[2].label).toBe('执行失败')
  expect(steps[3].label).toBe('验证需核对')
})

test('显式声明统一能力时仅提交一次，按行去重、评分排序和筛选，切换案例清空结果', async ({page}) => {
  const payloads: unknown[] = []
  const api = await backend(page, async (route,path) => {
    if(path==='/api/tasks') {
      payloads.push(route.request().postDataJSON())
      return route.fulfill({status:202,json:{task_id:'full-test'}})
    }
    return route.fulfill({json:path.endsWith('/result') ? {
      status:'succeeded',profile:{row_count:12},verified:true,
      anomaly:{method:'IForest',threshold:0.2,file:'sample.csv',field:'数量',
        points:Array.from({length:12},(_,i)=>({row_id:i,value:i*10,score:i/10,is_anomaly:i<2}))},
      issues:[{issue:'outlier',row_id:0,field:'数量'},{issue:'outlier',row_id:0,field:'数量'}],
      original_rows:[{row_id:0,file:'sample.csv',values:{数量:0,编码:'QA-0'}}],
      completion:{cells:[{row_id:3,field:'价格',before:null,after:22}]},
    }:{status:'succeeded'}})
  },false,[{...cases[0],modes:['governance']},cases[1]])
  await page.locator('#online-goal').fill('标记异常并补全空值')
  await button(page,'开始数据治理').click()
  await button(page,'确认提交').click()
  await page.getByRole('link',{ name:'查看任务结果'}).click()
  expect(payloads).toEqual([{case_id:'demo_01',mode:'governance',goal:'标记异常并补全空值'}])
  await button(page,'异常数据').click()
  const table = page.getByRole('table',{name:'异常数据明细'})
  await expect(table.locator('tbody tr')).toHaveCount(2)
  await expect(table.locator('tbody tr').first()).toContainText('row_id 1')
  await page.getByLabel('异常分数排序').selectOption('asc')
  await expect(table.locator('tbody tr').first()).toContainText('row_id 0')
  await page.getByLabel('记录范围').selectOption('all')
  await button(page,'下一页').click()
  await expect(table.locator('tbody tr')).toHaveCount(2)
  await page.getByLabel('搜索异常记录').fill('0')
  await page.getByRole('combobox', { name: '异常类型', exact: true }).selectOption({label:'异常数值'})
  await page.getByLabel('异常字段').selectOption({label:'数量'})
  await expect(table.locator('tbody tr')).toHaveCount(1)
  await button(page,'查看详情').click()
  await expect(page.getByRole('dialog')).toContainText('QA-0')
  await page.keyboard.press('Escape')
  await link(page,'工作台').click()
  await page.locator('#online-case').selectOption('demo_02')
  await expect(button(page,'开始数据治理')).toBeVisible()
  await link(page,'智能诊断').click()
  await expect(page.locator('main')).not.toContainText('sample.csv')
  api.verify()
})

test('D 的高优先级复核行可查证，待复核任务和无标记分数不泄露或推造异常',async({page})=>{
  const api=await backend(page,async(route,path)=>{
    const status=path.includes('guard')?'needs_review':'succeeded'
    return route.fulfill({json:!path.endsWith('/result')?{status}:path.includes('unknown')?{
      status,anomaly:{threshold:.3,points:[{row_id:'U',score:.99}]},
    }:{status,result:{status:'succeeded',verified:true,summary:{total_rows:2,alert_count:1},
      predictions:[{row_id:0,predicted_label:0,score:0},{row_id:'x',predicted_label:1,score:1.2}],
      issues:[{row_id:'x',anomaly_type:'formula_violation',column:'金额',actual_value:1709,expected_value:70,priority:'high'}]}}})
  })
  for(const id of ['native','unknown','guard']) {
    await recover(page,id)
    await page.getByRole('link',{name:'查看任务结果'}).click()
    await button(page,'异常数据').click()
    if(id==='native'){
      await expect(page.getByLabel('异常数据概览')).toContainText('50.0%')
      await expect(page.getByRole('table')).toContainText('1709')
      await expect(page.getByRole('table')).toContainText('待核查')
    } else if (id==='unknown'){
      await expect(page.getByRole('table')).toContainText('未提供判定')
      await expect(page.getByLabel('异常数据概览')).not.toContainText('%')
    } else {
      await expect(page.locator('main')).toContainText('任务待复核')
      await expect(page.locator('main')).not.toContainText(/1709|formula_violation/)
      await expect(page.getByRole('table',{name:'异常数据明细'})).toHaveCount(0)
    }
    await link(page,'工作台').click()
  }
  api.verify()
})

test('流接口不可用时按实际调用显示验证工具，不把计划或前一轮通过当成末轮结果', async ({ page }) => {
  const api = await backend(page, async (route, path) => {
    const id = path.split('/')[3]
    const status = 'succeeded'
    const request = { case_id: 'demo_01', mode: id === 'rules' ? 'diagnose' : 'governance' }
    const verified = (tool: string) => ({ tool, status: 'verified', verification: { passed: true } })
    const executions: object[] = [verified('run_rule_checks')]
    if (id !== 'rules') executions.push(verified('run_anomaly'))
    if (id === 'full') executions.push(verified('run_completion'))
    if (id === 'pending' || id === 'retry') {
      executions.push({ tool: id === 'retry' ? 'run_anomaly' : 'run_completion', status: 'completed' })
    }
    return route.fulfill({ json: path.endsWith('/result') ? {
      status, request, profile: { row_count: 10 }, issues: [],
      rounds: [{ plan: { tool: 'run_anomaly' } }], executions,
    } : { status, request } })
  })
  const steps = page.getByRole('list', { name: '智能治理流程' }).locator('small')
  await recover(page, 'rules')
  await expect(steps).toHaveText(['已执行', '非本次目标', '非本次目标', '规则检查通过', '可查询报告'])
  await steps.nth(3).click()
  await expect(page.getByRole('link', { name: '查看验证记录' })).toHaveAttribute('href', /diagnosis\?tab=execution/)
  await recover(page, 'full')
  await expect(steps).toHaveText(['已执行', '已执行', '已执行', '缺失补全通过', '可查询报告'])
  await recover(page, 'pending')
  await expect(steps.nth(3)).toHaveText('末轮待确认')
  await recover(page, 'retry')
  await expect(steps).toHaveText(['已执行', '已执行', '未提供结果', '末轮待确认', '可查询报告'])
  expect(api.calls.every(call => call.startsWith('GET '))).toBe(true)
  api.verify()
})

test('来源、行号、冲突预测、暂停和未返回阶段分开处理',()=>{
  const loc = {file:'a',fields:['数量'],ids:[],lines:['7'],basis:[],suggestions:[]}
  const data = anomalyData({records:[],issues:[{kind:'异常数值',severity:'高',title:'',id:'t',locations:[loc]}]},
    {axis:'异常分数',field:'数量',method:'IForest',unit:'',points:[
      {id:'7',file:'a',flagged:true,value:21},{id:'7',file:'a',flagged:false,value:12},
      {id:'7',file:'b',flagged:true,value:13},
    ]})
  expect(data.rows.length).toBe(3)
  expect(data.rows.find(r=>r.line)?.id).toBe('7')
  expect(data.conflicts).toBe(1)
  expect(data.rows[0].score).toBeUndefined()
  expect(remoteSteps([],'anomaly','running',true)[1].label).toBe('暂停查询')
  expect(remoteSteps([{issues:[]}],'diagnose','complete')[2].label).toBe('未提供结果')
})
