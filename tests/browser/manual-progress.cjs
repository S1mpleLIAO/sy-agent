const {test, before, after} = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const {execFileSync} = require('node:child_process')
const {chromium} = require('/pw')

const base = 'http://workbench.test'
const html = fs.readFileSync('/suite/procurement.html', 'utf8')
  .replace(/{%.*?%}/g, '').replace('{{ sy_origin | e }}', 'http://assistant.test')
  .replace('{{ sy_upload | e }}', '10').replace(/{{.*?}}/g, 'test')
let browser
before(async () => {
  browser = await chromium.launch({headless: true, executablePath: '/usr/bin/chromium-headless-shell',
    args: ['--disable-dev-shm-usage', '--disable-background-networking']})
})
after(async () => browser?.close())

function mixedPlan() {
  const lines = [1,2,3,4,5,6,7,8].map(n => ({
    n, name: (n <= 3 ? '测试接头' : '测试油缸') + n, qty: '10件', spec: 'A', unit: '件',
    progress: n === 1 ? '已生成' : '未生成', remaining: n === 1 ? '0' : '10',
    due: n === 3 ? '2026-03-31' : '2026-03-30',
  }))
  return {no: 'TEST-001', rev: '1', date: '2026-03-01', src: '模拟', lines, pending: []}
}

async function workbench(t, plan) {
  const page = await browser.newPage({locale: 'zh-CN', viewport: {width: 1430, height: 900}})
  const errors = [], saves = []
  page.setDefaultTimeout(4000)
  page.on('pageerror', e => errors.push(e.message))
  t.after(async () => {
    await page.close()
    assert.deepEqual(errors, [])
  })
  await page.route('**/*', route => {
    const req = route.request()
    const {origin, pathname} = new URL(req.url())
    if (origin !== base) return route.abort()
    if (pathname === '/procurement') return route.fulfill({contentType: 'text/html', body: html})
    if (pathname.startsWith('/assets/senyuan/'))
      return route.fulfill({path: '/static/' + pathname.split('/').pop()})
    if (pathname === '/api/method/senyuan.api.workspace')
      return route.fulfill({json: {message: {
        user: '测试用户', rows: [], plans: [plan], contracts: {}, suppliers: [], extensions: [],
      }}})
    if (pathname === '/api/method/senyuan.api.resolve_plan_row' && req.method() === 'POST') {
      const {data} = req.postDataJSON()
      saves.push(data)
      plan.pending = plan.pending.filter(x => x.row !== data.row)
      plan.lines.push({...data.line, n: Number(data.line.n), progress: '未生成'})
      plan.rev = String(Number(plan.rev) + 1)
      return route.fulfill({json: {message: plan.no}})
    }
    return route.abort()
  })
  await page.goto(base + '/procurement')
  const click = name => page.getByRole('button', {name, exact: true}).click()
  const progress = type => page.getByLabel('全部进度').selectOption(type)
  const numbers = () => page.locator('#list tbody tr td:nth-child(2)').allTextContents()
  await page.locator('#list tbody tr').first().waitFor()
  return {page, click, progress, numbers, saves, errors}
}

test('暂存行补正回填日期，保存后刷新原计划并保留附加备注', async t => {
  const dates = [
    ['2028年2月9日', '2028-02-09'],
    ['46111', '2026-03-30'],
    ['2026-03-30 00:00:00', '2026-03-30'],
    ['2026-02-30', '', '2026-02-28'],
    ['2026-03-308', '', '2026-03-31'],
    ['', ''],
  ]
  const plan = mixedPlan()
  plan.pending = dates.map(([raw], i) => ({
    row: 11 + i, reason: '数量无效', values: [String(9 + i), '模拟阀' + i, 'B', '待定', raw, 'ABC', '核对', '保留'],
  }))
  const {page, click, saves, errors} = await workbench(t, plan)
  await click('查看明细')
  for (const [i, [raw, prefill, due = prefill]] of dates.entries()) {
    await page.locator('#dlg summary').click()
    await page.getByRole('button', {name: '补正并加入计划'}).first().click()
    assert.deepEqual(errors, [])
    const date = page.locator('#dlg input[name=due]')
    assert.equal(await date.inputValue(), prefill, raw)
    if (due !== prefill) await date.fill(due)
    await page.locator('#dlg input[name=qty]').fill('3件')
    await click('确认加入计划')
    await page.locator('#dlg tbody').getByText('模拟阀' + i, {exact: true}).waitFor()
    assert.deepEqual(saves[i], {
      no: 'TEST-001', rev: String(i + 1), row: i + 11,
      line: {n: String(9 + i), name: '模拟阀' + i, spec: 'B', qty: '3件', due, code: 'ABC', note: '核对', extra: '保留'},
    })
  }
  assert.equal(saves.length, dates.length)
  assert.equal(await page.locator('#dlg summary').count(), 0)
})

test('按明细区分同一计划的 1 条已生成和 7 条未生成', async t => {
  const {click, progress, numbers} = await workbench(t, mixedPlan())
  await click('按明细')
  await progress('已生成')
  assert.deepEqual(await numbers(), ['1'])
  await progress('未生成')
  assert.deepEqual(await numbers(), ['2','3','4','5','6','7','8'])
  await progress('部分生成')
  assert.deepEqual(await numbers(), [])
})

test('部分生成和未全部生成随视图按行或整份计划判断', async t => {
  const plan = mixedPlan()
  Object.assign(plan.lines[1], {progress: '部分生成', remaining: '4'})
  const {page, click, progress, numbers} = await workbench(t, plan)
  const plans = () => page.locator('#list .planlink').allTextContents()
  await progress('部分生成')
  assert.deepEqual(await plans(), ['TEST-001'])
  await click('按明细')
  assert.deepEqual(await numbers(), ['2'])
  await progress('未全部生成')
  assert.deepEqual(await numbers(), ['2','3','4','5','6','7','8'])
  await click('按计划')
  assert.deepEqual(await plans(), ['TEST-001'])
  await progress('未生成')
  assert.deepEqual(await plans(), [])
  await progress('已生成')
  assert.deepEqual(await plans(), [])
})

test('进度、关键词和供货日期必须命中同一行，汇总和导出一致', async t => {
  const {page, click, progress, numbers} = await workbench(t, mixedPlan())
  await click('按明细')
  await progress('未生成')
  await page.getByLabel('日期类型').selectOption('due')
  await page.getByLabel('开始日期').fill('2026-03-30')
  await page.getByLabel('结束日期').fill('2026-03-30')
  await page.getByRole('searchbox').fill('接头')
  assert.deepEqual(await numbers(), ['2'])
  assert.equal(await page.locator('#sy-datecount').innerText(), '1 份计划 · 1 条明细')
  const [file] = await Promise.all([page.waitForEvent('download'), click('导出明细')])
  const data = execFileSync('python3', ['-c', [
    'import sys, json, zipfile, xml.etree.ElementTree as ET',
    'with zipfile.ZipFile(sys.argv[1]) as z:',
    '    sheet = ET.fromstring(z.read("xl/worksheets/sheet1.xml"))',
    'rows = [["".join(c.itertext()) for c in r] for r in sheet.findall(".//{*}row")]',
    'print(json.dumps([dict(zip(rows[0], r)) for r in rows[1:]]))',
  ].join('\n'), await file.path()], {encoding: 'utf8'})
  assert.deepEqual(JSON.parse(data).map(r => [r.品名, r.计划供货时间, r.生成进度]),
    [['测试接头2', '2026-03-30', '未生成']])
})
