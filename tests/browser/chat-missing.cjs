const {chromium}=require('/pw'),fs=require('fs'),assert=require('assert/strict')
;(async()=>{
const browser=await chromium.launch({headless:true,executablePath:'/usr/bin/chromium-headless-shell',args:['--disable-dev-shm-usage','--disable-background-networking']})
let page,f
try{
page=await browser.newPage({locale:'zh-CN',viewport:{width:1430,height:900}})
page.setDefaultTimeout(7500)
const errors=[]
page.on('pageerror',e=>{console.log('error',e.message.slice(0,120));errors.push(e.message)})
const base=process.env.TEST_FRAPPE_ORIGIN||'http://192.0.2.10:18384'
const html=fs.readFileSync('/suite/procurement.html','utf8').replace(/{%.*?%}/g,'').replace('{{ sy_origin | e }}',base.replace(':18384',':18385')).replace('{{ sy_upload | e }}','10').replace(/{{.*?}}/g,'test')
const lines=[1,2,3].map(n=>({n,progress:'未生成',name:'模拟测试'+n,qty:'10件',unit:'件',remaining:'10',spec:n===1?'':'A',code:'WGQA',due:'2026-12-21',allocRev:'abc'}))
const plan={no:'YY-900001',rev:'1',date:'2026-12-18',src:'液压',lines}
const item={id:'att_fixture',filename:'测试.xlsx',inputName:'测试.xlsx',size:3,status:'ready',parseStatus:'none',digestStatus:'none'}
const calls=[];let confirm=0, version=0
await page.route('**/*',async r=>{
 const req=r.request(),url=new URL(req.url()),p=url.pathname
 const json=obj=>r.fulfill({json:obj})
 if(url.port==='18384'){
 if(p==='/procurement')return r.fulfill({contentType:'text/html',body:html})
 if(p.startsWith('/assets/senyuan/')){
   const name=p.split('/').pop(),path=(fs.existsSync('/suite/'+name)?'/suite/':'/static/')+name
   if(!fs.existsSync(path))return r.abort()
   return r.fulfill({path})
 }
 if(p.endsWith('.workspace'))return json({message:{user:'测试用户',rows:[],plans:[],contracts:{},suppliers:[],extensions:[]}})
 if(p.endsWith('login_ticket'))return json({message:'synthetic-ticket'})
 if(p.endsWith('dialog.flow')){
    const {action,data}=req.postDataJSON();calls.push(action)
    const ok=message=>json({message})
    if(action==='draft_read'||action==='draft_status')return ok({version:String(version)})
    if(action==='draft_save')return ok({version:String(++version)})
    if(action==='receipts')return ok([])
    if(action==='inspect'){assert.equal(data.filedata,'YWJj');return ok({...plan,key:'file',pending:[],sheets:['计划','备货'],sheet:'计划'})}
    if(action==='plans')return ok([{name:plan.no,plan_date:plan.date,origin_label:plan.src}])
    if(action==='plan')return ok(plan)
    if(action==='matches')return ok({fields:[],suppliers:['模拟甲','模拟乙'],matches:lines.map(({n})=>({n,bulkVendor:n===1?'模拟甲':'',review:n===2?'hash':'',flags:n===2?[{reason:'同编码、不同规格'}]:[],options:[{vendor:'模拟甲',count:n===1?85:3,kind:n===1?'no_code':'exact',last:'2026-12-02'}],possible:n===3?[{id:'TZ-SAME',rev:'rev1',vendor:'模拟甲',qty:'10件'}]:[]}))})
    if(action==='preview'){
      if(data.kind==='import')return ok({ticket:'import',count:3})
      const b=data.batches[0]
      assert.equal(b.links['3'].id,'TZ-SAME')
      assert.equal(b.reviews['2'],'hash')
      assert.equal(b.parts['2'].rows.length,2)
      assert.equal(b.vendors['1'],'模拟甲');assert.equal(b.parts['1'].bulk,true)
      return ok({ticket:'final',summary:[[plan.no,'1','测试1','新建','模拟甲','10件'],[plan.no,'2','测试2','新建','模拟甲','6件'],[plan.no,'2','测试2','新建','模拟乙','4件'],[plan.no,'3','测试3','关联 TZ-SAME','模拟甲','10件']]})
    }
    if(action==='approve'){
      confirm++;assert.equal(data.ticket,confirm===1?'import':'final')
      return ok({draftVersion:String(++version),kind:confirm===1?'import':'generate',plan:plan.no,ids:confirm===1?[]:['TZ-A','TZ-B','TZ-C','TZ-SAME'],links:confirm===1?0:1,time:'12:00'})
    }
 }
 if(p.endsWith('/mcp'))return json({result:{structuredContent:{result:{identity:'mock',role:'采购员'}}}})
 }
 if(url.port==='18385'){
 if(p.startsWith('/embed/'))return r.fulfill({path:'/web/sy.html'})
 if(p.startsWith('/assets/')&&fs.existsSync('/web'+p))return r.fulfill({path:'/web'+p})
 if(p.endsWith('/sessions'))return json({workspaceId:'test',channelId:'test',token:'emb_synthetic',expiresAt:Date.now()/1000+7200})
 if(p.includes('/channels/'))return json({answerMode:'agent',title:'森远采购助手',access:'member',greeting:'模拟环境',starters:['导入采购计划']})
 if(p.endsWith('/attachments'))return json({items:[item],failures:[]})
 if(p.endsWith('/files/content'))return r.fulfill({body:'abc'})
 if(p.endsWith('/conversations')&&req.method()==='POST')return json({id:'conv-demo',title:'采购'})
 if(p.endsWith('/messages'))return json({messageId:'test-message'})
 if(p.endsWith('/conv-demo'))return json({id:'conv-demo',title:'采购',running:false})
 if(p.includes('/events'))return r.fulfill({contentType:'text/event-stream',body:': ok\n\n'})
 if(p.startsWith('/api/'))return json({items:[],next:null})
 }
 return r.abort()
})
await page.goto(base+'/procurement#assistant')
f=page.frameLocator('#sy-chat iframe')
await f.locator('.kw-chat-embedded-empty').waitFor()
console.log('Native KnowWork rendered')
const composer=f.locator('textarea,[contenteditable=true]').first()
await composer.fill('上传这个采购计划并生成台账')
await f.locator('input[type=file]').first().setInputFiles({name:item.filename,mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:Buffer.from('abc')})
await f.getByText(item.filename,{exact:false}).first().waitFor()
await page.waitForTimeout(360)
await composer.press('Enter')
const btn=name=>f.getByRole('button',{name,exact:true}).first()
const card=f.locator('.syd')
await card.waitFor()
if(await btn('从会话附件导入计划').count()){
 await btn('从会话附件导入计划').click()
 await f.getByText('1 · 测试.xlsx',{exact:false}).first().click()
 const last=card.locator('.kw-question button').last();await last.click()
}
await btn('确认导入计划').waitFor()
assert.equal(await card.locator('tbody tr').count(),0)
assert.equal(await card.count(),1)
assert.equal(confirm,0)
await btn('确认导入计划').click()
await btn('查看或调整全部（3）').waitFor()
assert.equal(await card.locator('.syd-line').count(),2)
assert.equal(await f.getByLabel('第1行供应商1').count(),0)
assert.equal(await btn('确认生成台账').count(),0)
await btn('查看或调整全部（3）').click()
await page.setViewportSize({width:390,height:820})
await page.waitForTimeout(200)
assert(await card.evaluate(x=>x.scrollWidth<=x.clientWidth+1))
assert(await card.locator('.syd-review').evaluate(x=>x.scrollWidth<=x.clientWidth+2))
const row1=card.locator('.syd-line').first()
assert.match(await row1.innerText(),/品名和规格一致，编码不全/)
assert.match(await row1.innerText(),/85 条历史记录/)
assert.equal(await f.getByLabel('第1行供应商1').inputValue(),'模拟甲')
assert.equal(await f.getByLabel('第2行供应商1').inputValue(),'')
assert.equal(confirm,1)
const second=card.locator('.syd-line').nth(1)
await second.locator('input[type=checkbox]').first().check()
await f.getByLabel('第2行供应商1').fill('模拟甲')
await f.getByLabel('第2行数量1').fill('6')
await second.getByText('拆给另一家',{exact:false}).click()
await f.getByLabel('第2行供应商2').fill('模拟乙')
const third=card.locator('.syd-line').nth(2)
await third.locator('input[type=radio]').first().check()
await third.locator('input[type=checkbox]').check()
await btn('确认生成台账').waitFor()
assert.equal(confirm,1)
await f.getByLabel('第1行数量1').fill('7')
assert.equal(await btn('确认生成台账').count(),0)
await f.getByLabel('第1行数量1').fill('10')
await btn('确认生成台账').waitFor()
assert.equal(confirm,1)
await btn('确认生成台账').click()
await f.getByText('新增 3 条台账，关联 1 条',{exact:false}).first().waitFor()
assert.equal(confirm,2);assert.equal(page.url(),base+'/procurement#assistant')
assert.equal(page.context().pages().length,1)
assert.equal(errors.length,0)
console.log('PASS native file, choices, split, link, review, approvals, receipt; remained in chat throughout',calls.join(','))
}catch(e){console.log(String(e).slice(0,360));if(f)console.log((await f.locator('body').innerText({timeout:900}).catch(()=>'-')).slice(-530));process.exitCode=1}finally{await browser.close()}
})()
