// Real embedded KnowWork conversation and procurement bridge, using only offline SSE/HTTP fixtures.
const { chromium } = require('/pw')
const fs = require('fs')
const assert = require('assert/strict')
const base = process.env.TEST_FRAPPE_ORIGIN || 'http://192.0.2.10:18384'
const html = fs.readFileSync('/suite/procurement.html', 'utf8')
  .replace(/{%.*?%}/g, '').replace('{{ sy_origin | e }}', base.replace(':18384', ':18385'))
  .replace('{{ sy_upload | e }}', '10').replace(/{{.*?}}/g, 'test')
const plans = ['YY-701', 'YY-702']
const lines = [1, 2, 7].map(n => ({
  n, name:'样件' + n, spec:'A', code:'QA' + n, note:'', due:'2026-12-21', unit:'件',
  qty:'10件', remaining:'10', progress:'未生成', allocRev:'a1',
}))
const pick = { line:'2', rows:[{ vendor:'样例乙', qty:'' }], link:'' }
const offer = { kind:'generate', no:plans[0], rev:'v1', numbers:[2], picks:[] }
const initial = { ...offer, picks:[pick], adjustOnly:true }

async function check(browser, scenario) {
  const page = await browser.newPage({ locale:'zh-CN', viewport:{ width:1430, height:900 } })
  page.setDefaultTimeout(8000)
  const offers = new Map(), events = [], matches = [], previews = [], approvals = [], errors = []
  page.on('pageerror', e => errors.push(e.message))
  let version = 0, snapshot
  if (scenario === 'resume' || scenario === 'conflict') {
    version = 1
    snapshot = { stage:'review', turn:'run-1', blocked:false, plans:[{
      no:plans[0], rev:'v1', lines:[1,2,7].map(n => ({
        n:String(n), rev:'a1', selected:n!==2, changed:true, rows:[{vendor:'样例丙',qty:'10'}],
        link:'', reason:'', extension:{}, hasFiles:false,
      })),
    }] }
  }
  let revision = 'v1'
  let releasePreview
  const heldPreview = new Promise(resolve => { releasePreview = resolve })
  function reply(proposal, method, failed = false) {
    const turn = offers.size + 1
    const ref = turn.toString(16).padStart(16, '0')
    offers.set(ref, proposal)
    function event(type, role, text, tool) {
      const seq = events.length + 1
      const data = { schema_version:'events.v1', type, seq, run_id:'run-' + turn, time:seq,
        item_id:role ? role + turn : null, kind:role ? 'message' : null, data:role ? { role, text } : {} }
      if (scenario === 'attachment' && role === 'user')
        data.data.attachments = [{name:'计划.xlsx', size:3, path:'input/计划.xlsx'}]
      if (tool) Object.assign(data, { item_id:'call-' + turn, kind:'tool', data:tool })
      events.push('id: ' + seq + '.0\nevent: message\ndata: ' + JSON.stringify(data) + '\n\n')
    }
    event('run.started')
    event('item.completed', 'user', '核对采购计划')
    if (method) {
      event('item.started', null, null, { name:'mcp__syfrappe__call_method',
        arguments:{ method:'senyuan.native.' + method, args:{ data:{ no:plans[0], numbers:[2] } } } })
      const result = proposal ? { count:0, card:'SYD-' + ref } : { count:0 }
      event(failed ? 'item.failed' : 'item.completed', null, null,
        { text:failed ? '部分序号不属于该采购计划' : JSON.stringify(result) })
      event('item.completed', 'assistant', '答复第' + turn + '轮')
    } else event('item.completed', 'assistant', '请核对。\nSYD-' + ref)
    event('run.completed')
    return ref
  }
  const f = page.frameLocator('#sy-chat iframe')
  const card = f.locator('.syd')
  const button = name => card.getByRole('button', { name, exact:true }).first()
  const confirm = button('确认生成台账')
  const isPreview = req => req.url().endsWith('dialog.flow') && req.postDataJSON().action === 'preview'
  const scope = () => previews.at(-1).map(b => [b.no, b.numbers])
  async function propose(proposal) {
    const ref = reply(proposal)
    await page.waitForResponse(r => r.url().endsWith('dialog.flow') && r.request().postDataJSON().data.ref === ref)
    await f.locator('.syd[aria-busy=false]').waitFor()
  }
  try {
    await page.route('**/*', async route => {
      const req = route.request(), url = new URL(req.url()), path = url.pathname
      const json = obj => route.fulfill({ json:obj })
      const ok = message => json({ message })
      if (url.port === '18384') {
        if (path === '/procurement') return route.fulfill({ contentType:'text/html', body:html })
        if (path.startsWith('/assets/senyuan/')) {
          const name = path.split('/').pop()
          const file = (fs.existsSync('/suite/' + name) ? '/suite/' : '/static/') + name
          return fs.existsSync(file) ? route.fulfill({ path:file }) : route.abort()
        }
        if (path.endsWith('.workspace')) return ok({ user:'测试用户', rows:[], plans:[], contracts:{}, suppliers:[], extensions:[] })
        if (path.endsWith('login_ticket')) return ok('offline-ticket')
        if (path.endsWith('dialog.flow')) {
          const { action, data } = req.postDataJSON()
          if (action === 'draft_read' || action === 'draft_status') return ok({version:String(version), snapshot})
          if (['draft_save','preview','approve'].includes(action) && data.draftVersion!==String(version))
            return ok({outdated:true})
          if (action === 'draft_save') {
            snapshot = data.snapshot
            return ok({version:String(++version)})
          }
          if (action === 'receipts') return ok(scenario === 'batch' ? [
            { kind:'batch_import', plans, plan:plans[0], ids:[], links:0, time:'12:00', turn:'run-1' }
          ] : [])
          if (action === 'inspect') return ok({ no:'YY-900002', rev:'v1', date:'2026-12-20',src:'样例',lines,key:'doc',pending:[],sheets:['计划'],sheet:'计划' })
          if (action === 'offer') return ok(offers.get(data.ref))
          if (action === 'plan') return ok({ no:data.no, rev:revision, date:'2026-12-18', src:'样例', lines })
          if (action === 'matches') {
            matches.push([data.no, data.numbers])
            return ok({ fields:[], suppliers:['样例甲', '样例乙', '样例丙'],
              matches:data.numbers.map(n => ({ n, bulkVendor:'样例甲', flags:[], review:'', options:[], possible:[] })) })
          }
          if (action === 'preview') {
            if (data.kind==='import') return ok({ticket:'import',count:3})
            previews.push(data.batches)
            if (scenario === 'late' && previews.length === 1) await heldPreview
            const summary = data.batches.flatMap(b => b.numbers.map(n => [b.no, String(n), '样件' + n, '新建', b.vendors[n], '10件']))
            return ok({ ticket:'preview-' + previews.length, summary })
          }
          if (action === 'approve') {
            approvals.push(data.ticket)
            return ok({ draftVersion:String(++version),kind:'generate', plan:plans[0], ids:['TZ-DEMO'], links:0, time:'12:01' })
          }
        }
        if (path.endsWith('/mcp')) return json({ result:{ structuredContent:{ result:{ identity:'mock', role:'采购员' } } } })
      }
      if (url.port === '18385') {
        if (path.startsWith('/embed/')) return route.fulfill({ path:'/web/sy.html' })
        if (path.startsWith('/assets/') && fs.existsSync('/web' + path)) return route.fulfill({ path:'/web' + path })
        if (path.endsWith('/files/content')) return route.fulfill({body:'abc'})
        if (path.endsWith('/sessions')) return json({ workspaceId:'test', channelId:'test', token:'emb_offline', expiresAt:Date.now()/1000+3600 })
        if (path.includes('/channels/')) return json({ answerMode:'agent', title:'采购助手', access:'member', greeting:'模拟环境', starters:[] })
        if (path.endsWith('/conversations') && req.method() === 'POST') return json({ id:'conv-demo', title:'采购' })
        if (path.endsWith('/messages')) return json({ messageId:'user1' })
        if (path.endsWith('/conv-demo')) return json({ id:'conv-demo', title:'采购', running:false })
        if (path.endsWith('/events')) return route.fulfill({ contentType:'text/event-stream', body:events.join('') || ': ok\n\n' })
        if (path.startsWith('/api/')) return json({ items:[], next:null })
      }
      return route.abort()
    })
    await page.goto(base + '/procurement#assistant')
    await f.locator('.kw-chat-embedded-empty').waitFor()
    const composer = f.locator('textarea,[contenteditable=true]').first()
    await composer.fill('核对采购计划')
    if (scenario === 'batch') reply({ kind:'import' })
    else if (scenario === 'attachment') reply(offer, 'build_ledger')
    else if (scenario === 'replay') reply({ ...initial, operation:'assign' })
    else if (scenario === 'legacy') reply({ kind:'generate', no:plans[0], numbers:[], picks:[pick] })
    else if (['stopped', 'late'].includes(scenario)) reply({ ...offer, numbers:[] })
    else reply(initial)
    await composer.press('Enter')
    if (scenario === 'attachment') {
      // An eager build call for an old plan cannot supersede review of the new Excel.
      await button('确认导入计划').or(confirm).first().waitFor()
      assert.equal(await confirm.count(),0, 'fresh workbook must enter import review first')
      assert.match(await card.innerText(),/YY-900002/)
      assert.deepEqual(matches,[])
      return
    }
    if (scenario === 'resume' || scenario === 'conflict') {
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0],[1,7]]], 'restore selection before interpreting historical suggestions')
      assert.equal(await card.getByLabel('第1行供应商1').inputValue(),'样例丙')
      assert.equal(version,1, 'restoring must not invalidate another tab by itself')
      if (scenario === 'conflict') {
        version++
        await confirm.click()
        await button('载入最新进度').waitFor()
        assert.equal(await confirm.count(),0)
        assert.deepEqual(approvals,[])
      } else {
        await propose({ ...offer, operation:'add', numbers:[2] })
        await confirm.waitFor()
        assert.deepEqual(scope(),[[plans[0],[1,2,7]]])
        assert.equal(previews.at(-1)[0].vendors['1'],'样例丙')
        assert.equal(snapshot.turn,'run-2')
      }
      return
    }
    if (scenario === 'replay') {
      // On reload KnowWork replays the last proposal, but the wider draft no longer exists.
      await card.getByRole('alert').or(confirm).first().waitFor()
      assert.equal(await confirm.count(), 0, 'a supplier edit without its original draft must never create a narrower scope')
      assert.deepEqual(previews, [])
      assert.match(await card.innerText(), /完整.*范围/)
      return
    }
    if (scenario === 'stopped') {
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0], [1, 2, 7]]])
      reply(undefined, 'query')
      await f.getByText('答复第2轮', { exact:true }).waitFor()
      assert.equal(await confirm.isEnabled(), true, 'an unrelated empty query must preserve the review')
      reply(undefined, 'build_ledger', true)
      await f.getByText('答复第3轮', { exact:true }).waitFor()
      assert.equal(await confirm.isVisible(), false, 'a failed scope change must hide the whole-plan ticket')
      await card.getByRole('alert').waitFor()
      await propose(offer)
      await confirm.waitFor()
      reply({ kind:'allocated', no:plans[0], picks:[], numbers:[] }, 'build_ledger')
      await f.getByText('答复第5轮', { exact:true }).waitFor()
      await card.getByRole('alert').waitFor()
      assert.match(await card.innerText(), /已全部分配/)
      assert.equal(await confirm.isVisible(), false)
      assert.equal(previews.length, 2)
      assert.deepEqual(approvals, [])
      assert.deepEqual(errors, [])
      return
    }
    if (scenario === 'late') {
      await page.waitForRequest(isPreview)
      reply(undefined, 'build_ledger')
      await f.getByText('答复第2轮', { exact:true }).waitFor()
      const delivered = page.waitForResponse(res => isPreview(res.request()))
      releasePreview()
      await delivered
      await card.locator('[role=alert], .kw-approval').first().waitFor()
      assert.equal(await confirm.isVisible(), false, 'a late whole-plan preview must stay hidden after zero remaining')
      assert.deepEqual(approvals, [])
      assert.deepEqual(errors, [])
      return
    }
    if (scenario === 'batch') {
      await button('继续匹配供应商').click()
      await button('查看或调整全部（6）').click()
      await card.getByLabel('第7行供应商1').first().fill('样例丙')
      await button('暂不处理').click()
      await confirm.waitFor()
      await propose(initial)
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0], [2, 7]], [plans[1], [1, 2, 7]]])
      assert.deepEqual(previews.at(-1)[0].vendors, { 2:'样例乙', 7:'样例丙' })
      await propose({ ...offer, operation:'add', numbers:[1] })
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0],[1,2,7]], [plans[1],[1,2,7]]])
      await propose({ ...offer, operation:'remove', numbers:[1] })
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0],[2,7]], [plans[1],[1,2,7]]])
      await propose({ ...offer, numbers:[2, 7], picks:[pick] })
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0], [2, 7]]], 'an assignment with explicit scope must exclude the other plan')
      assert.deepEqual(previews.at(-1)[0].vendors, { 2:'样例乙', 7:'样例丙' })
      await propose(offer)
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0], [2]]], 'explicit numbers must replace the entire batch scope')
      assert.deepEqual(previews.at(-1)[0].vendors, { 2:'样例乙' })
      assert.equal(await card.locator('.syd-group').count(), 1)
    } else {
      await confirm.waitFor()
      assert.deepEqual(matches, [[plans[0], [2]]], 'first proposal must only request the assigned line')
      assert.deepEqual(scope(), [[plans[0], [2]]])
      assert.equal(await card.getByLabel('第2行供应商1').inputValue(), '样例乙')
      if (scenario === 'all') {
        await propose({ ...offer, operation:'replace', numbers:[] })
        await confirm.waitFor()
        assert.deepEqual(scope(), [[plans[0], [1,2,7]]], 'explicit whole-plan replacement must supersede a narrow draft')
        return
      }
      if (scenario === 'updated') {
        revision = 'v2'
        await propose({ ...offer, operation:'add', rev:revision, numbers:[7] })
        await card.getByRole('alert').waitFor()
        assert.equal(await confirm.count(),0)
        await propose({ ...offer, operation:'replace', rev:revision, numbers:[2,7] })
        await card.getByRole('alert').or(confirm).first().waitFor()
        assert.equal(await confirm.count(),1,'an explicit fresh selection should recover from plan changes')
        assert.deepEqual(scope(), [[plans[0], [2,7]]])
        assert.equal(previews.at(-1)[0].vendors[2], '样例甲', 'v1 allocation must not carry over')
        return
      }
      if (scenario === 'empty') {
        await propose({ ...offer, operation:'remove' })
        await f.locator('.kw-chat-context').filter({hasText:'已选 0 条'}).waitFor()
        assert.doesNotMatch(await f.locator('.kw-chat-context').innerText(), /待确认生成/)
        assert.equal(await confirm.count(),0)
        assert.doesNotMatch(await card.innerText(),/无待采需求/, 'removed rows are still open on the original plan')
        return
      }
      if (scenario === 'overlap' || scenario === 'collapse') {
        const split = { ...pick, rows:[{vendor:'样例甲',qty:'4'},{vendor:'样例乙',qty:'6'}] }
        await propose({ ...initial, operation:'assign', picks:[split] })
        await confirm.waitFor()
        assert.equal(previews.at(-1)[0].parts['2'].rows.length,2)
        const count = previews.length
        await propose({ ...offer, operation:scenario === 'overlap' ? 'add' : 'assign', picks:[pick] })
        await card.getByRole('alert').or(confirm).first().waitFor()
        assert.equal(previews.length,count,'must not silently replace a split with a single supplier')
        assert.equal(await confirm.count(),0)
        return
      }
      if (scenario === 'delta') {
        const extra = { line:'7', rows:[{vendor:'样例丙',qty:''}], link:'' }
        await propose({ ...offer, operation:'add', numbers:[7], picks:[extra] })
        await confirm.waitFor()
        assert.deepEqual(scope(), [[plans[0], [2,7]]], 'adding a row must retain the original selection')
        assert.deepEqual(previews.at(-1)[0].vendors, {2:'样例乙',7:'样例丙'})
        await card.getByLabel('第2行供应商1').fill('样例甲')
        await confirm.waitFor()
        const context = f.locator('.kw-chat-context')
        await context.waitFor()
        assert.match(await context.innerText(), /2 条/)
        // Observe the actual native follow-up request, including unsaved manual edits.
        const request = page.waitForRequest(r => r.url().endsWith('/messages') && r.method()==='POST')
        await composer.fill('核对一下当前范围')
        await composer.press('Enter')
        const sent = (await request).postData()
        assert.match(sent,/样例甲/)
        assert.match(sent,/样例丙/)
        assert.doesNotMatch(sent,/样例乙|preview-|allocRev/)
        reply(undefined, 'query')
        await f.getByText('答复第3轮',{exact:true}).waitFor()
        const split = { line:'7', rows:[{vendor:'样例甲',qty:'4'},{vendor:'样例乙',qty:'6'}],link:'' }
        await propose({...initial, operation:'assign', numbers:[7], picks:[split]})
        await confirm.waitFor()
        assert.deepEqual(scope(),[[plans[0],[2,7]]])
        assert.equal(previews.at(-1)[0].vendors[2],'样例甲')
        await propose({...offer,operation:'remove',numbers:[2]})
        await confirm.waitFor()
        assert.deepEqual(scope(),[[plans[0],[7]]])
        assert.deepEqual(previews.at(-1)[0].parts['7'].rows.map(x=>[x.vendor,String(x.qty)]),[['样例甲','4'],['样例乙','6']])
        await propose({...offer,operation:'remove',numbers:[7]})
        assert.equal(await confirm.count(),0,'last removal must not select all')
        assert.match(await card.innerText(),/没有选中/)
        await propose({...offer,operation:'add',numbers:[7],picks:[extra]})
        await confirm.waitFor()
        assert.deepEqual(scope(),[[plans[0],[7]]])
        await propose({...initial,operation:'assign'})
        await card.getByRole('alert').waitFor()
        assert.equal(await confirm.count(),0,'supplier edits cannot add an unselected line')
        assert.deepEqual(approvals,[])
        assert.deepEqual(errors,[])
        return
      }
      if (scenario === 'legacy') {
        assert.deepEqual(approvals, [])
        assert.deepEqual(errors, [])
        return
      }
      if (scenario === 'initial') {
        await button('查看或调整全部（1）').click()
        await card.getByText('重新加载计划', { exact:true }).click()
        // The old button may still be visible until the fresh plan arrives.
        const reloaded = page.waitForResponse(res => isPreview(res.request()))
        await button('重新匹配供应商').click()
        await reloaded
        await confirm.waitFor()
        assert.deepEqual(matches.at(-1), [plans[0], [2]], 'reload must preserve scope')
      }
      for (const invalid of [
        { ...offer, picks:[{ ...pick, line:'7' }] },
        { ...initial, picks:[], numbers:[] },
        { ...offer, rev:'obsolete' },
        { ...offer, numbers:[99] },
        {},
      ]) {
        const count = previews.length
        await propose(invalid)
        assert.equal(await confirm.isVisible(), false, 'a failed proposal must hide the previous approval')
        await card.getByRole('alert').waitFor()
        assert.equal(previews.length, count)
      }
      await propose({ ...offer, picks:[pick] })
      await confirm.waitFor()
      assert.deepEqual(scope(), [[plans[0], [2]]])
    }
    assert.deepEqual(approvals, [])
    assert.match(await card.getByLabel('本次入账明细').innerText(), /YY-701 第 2 行.*10件.*样例/)
    await confirm.click()
    await card.getByText(/新增 1 条台账/).first().waitFor()
    assert.deepEqual(approvals, ['preview-' + previews.length])
    assert.deepEqual(errors, [])
  } catch (e) {
    console.error(scenario, (await card.innerText({ timeout:800 }).catch(() => '-')).slice(-300), errors)
    throw e
  } finally {
    releasePreview()
    await page.close()
  }
}

;(async () => {
  const browser = await chromium.launch({ headless:true, executablePath:'/usr/bin/chromium-headless-shell',
    args:['--disable-dev-shm-usage', '--disable-background-networking'] })
  try {
    for (const scenario of ['resume','conflict','attachment', 'all', 'replay', 'overlap', 'collapse', 'updated', 'empty', 'delta', 'legacy', 'batch', 'initial', 'stopped', 'late']) {
      try {
        await check(browser, scenario)
        console.log('PASS chat scope', scenario)
      } catch (e) {
        console.error(e)
        process.exitCode = 1
      }
    }
  } finally {
    await browser.close()
  }
})()
