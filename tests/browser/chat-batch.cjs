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
const items=[1,2,3,4].map((n,i)=>({...item,id:'att_file_'+n,filename:'批次'+n+'.xlsx',inputName:'批次'+n+'.xlsx'}))
const upload=items.map(x=>({name:x.filename,mimeType:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',buffer:Buffer.from('abc')}))
const accepted=['YY-701','YY-702']
let expired=false, rechecked=0
function parsed(d){
 if(expired && d.sheet) rechecked++
 assert.equal(d.filedata,'YWJj')
 assert.equal(d.batch,true)
 const i=items.findIndex(v=>v.filename===d.filename)+1
 const sheets=['计划','需求','参考']
 if(i===2 && !d.sheet)return {sheets}
 if(i===4)return {issue:'表头与采购模板不符',sheets,sheet:'计划'}
 return {key:'k'+i, no:'YY-70'+i, date:'2026-12-18', src:'液压', sheets, sheet:d.sheet||'计划',lines:[{n:1,name:'<模拟件>',qty:'2件',flags:['缺编码'],spec:'AB'+i,code:'',due:'2026-12-19',note:''}],pending:[]}
}
function checked(d){
 assert.equal(d.kind,'batch_import')
 assert.deepEqual(d.files.map(x=>x.key),['k1','k2','k3'])
 assert.equal(d.files[0].confirmed,true)
 assert.equal(d.files[0].date,'2026-12-19')
 return {ticket:expired?'renewed':'multi',warnings:expired?['YY-701 与 YY-700 的计划日期和明细一致。请核对，只有独立需求才分别导入。']:[],count:2,lineCount:2,rows:d.files.map((x,i)=>({...x,filename:items[i].filename,sheet:i===1?'需求':'计划',count:1,pending:0,reason:i===2?'已有计划 YY-703，不会覆盖':'',changes:i===2?['数量有变化']:[]}))}
}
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
    if(action==='inspect')return ok(parsed(data))
    if(action==='matches')return ok({fields:[],suppliers:['模拟甲'],matches:lines.map(({n})=>({n,bulkVendor:'模拟甲',review:'',flags:[],possible:[],options:[]}))})
    if(action==='preview'){
      if(data.kind==='batch_import')return ok(checked(data))
      assert.equal(data.kind,'generate')
      assert.deepEqual(data.batches.map(b=>b.no),accepted)
      return ok({warnings:['同日相似需求，模拟计划甲第1行和乙第2行。请核对后分别生成。'],ticket:'second',summary:accepted.flatMap(no=>lines.map(l=>[no,String(l.n),l.name,'新建','模拟甲','10件']))})
    }
    if(action==='approve'){
      if(!expired){
        assert.equal(data.ticket,'multi')
        expired=true
        return r.fulfill({status:417,headers:{'X-SY-Review-Expired':'1'},json:{}})
      }
      confirm++
      assert.equal(data.ticket,confirm===1?'renewed':'second')
      return ok({draftVersion:String(++version),kind:confirm===1?'batch_import':'generate',plans:accepted,plan:accepted[0],ids:confirm===1?[]:['1','2','3','4','5','6'],links:0,time:'12:00'})
    }
    if(action==='plan')return ok({...plan,no:data.no})

 }
 if(p.endsWith('/mcp'))return json({result:{structuredContent:{result:{identity:'mock',role:'采购员'}}}})
 }
 if(url.port==='18385'){
 if(p.startsWith('/embed/'))return r.fulfill({path:'/web/sy.html'})
 if(p.startsWith('/assets/')&&fs.existsSync('/web'+p))return r.fulfill({path:'/web'+p})
 if(p.endsWith('/sessions'))return json({workspaceId:'test',channelId:'test',token:'emb_synthetic',expiresAt:Date.now()/1000+7200})
 if(p.includes('/channels/'))return json({answerMode:'agent',title:'森远采购助手',access:'member',greeting:'模拟环境',starters:['导入采购计划']})
 if(p.endsWith('/attachments')){
   if(req.method()==='POST'){
     const posted=req.postDataBuffer().toString('utf8')
     const requested=items.filter(x=>posted.includes(x.filename))
     assert.equal(requested.length,1)
     return json({items:requested,failures:[]})
   }
   return json({items,failures:[]})
 }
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
const uploader=f.locator('input[type=file]').first()
assert(await uploader.evaluate(e=>e.multiple))
await uploader.setInputFiles(upload)
await f.getByText(items[1].filename,{exact:false}).first().waitFor()
await page.waitForTimeout(400)
await composer.press('Enter')
const scope=f
const btn=name=>scope.getByRole('button',{name,exact:true}).first()
const card=f.locator('.syd')
await card.waitFor()
await page.waitForTimeout(320)
if(await btn('从会话附件导入计划').count())await btn('从会话附件导入计划').click()
if(await btn('全部核对（4 份）').count())await btn('全部核对（4 份）').click()
await scope.getByText('表头与采购模板不符',{exact:false}).first().waitFor()
await card.getByLabel('工作表 2').selectOption({label:'需求'})
await card.getByText('YY-702',{exact:false}).first().waitFor()
await btn('修改信息').click()
await card.locator('input[type=date]').first().fill('2026-12-19')
await card.getByText(/已核对变更/).first().click()
assert.equal(await card.locator('tbody td').nth(1).innerText(),'<模拟件>')
await card.getByRole('button',{name:'本次排除'}).last().click()
await scope.getByText(/已有计划 YY-703/).first().waitFor()
assert.equal(confirm,0)
await btn('确认导入计划').click()
await card.locator('input[type=checkbox]:not(:checked)').first().waitFor()
assert(rechecked>=3,'expired import must re-read selected original attachments')
assert.equal(confirm,0)
assert.equal(await card.locator('input[type=date]').first().inputValue(),'2026-12-19')
assert.equal(await card.locator('input[type=checkbox]').first().isChecked(),false)
await card.getByText(/已核对变更/).first().click()
await scope.getByText(/已有计划 YY-703/).first().waitFor()
await card.getByText(/YY-701 与 YY-700/).first().waitFor()
await btn('确认按独立需求导入').click()
await btn('确认生成台账').waitFor()
assert(await card.getByText('同日相似需求，模拟计划甲第1行和乙第2行。请核对后分别生成。',{exact:true}).isVisible(),'预览应显示批内相似需求')
assert.equal(await card.count(),1)
assert.equal(await card.locator('.syd-line').count(),0)
assert.equal(confirm,1)
await btn('确认生成台账').click()
await card.getByText(/新增 6 条台账/).first().waitFor()
assert.equal(page.url(),base+'/procurement#assistant')
assert.equal(page.context().pages().length,1)
assert.equal(confirm,2);assert.equal(errors.length,0)
console.log('PASS multi-file, sheet switch, metadata review, invalid/duplicate skipped, one review per stage, combined receipt')
}catch(e){console.log(String(e).slice(0,360));if(f)console.log((await f.locator('body').innerText({timeout:900}).catch(()=>'-')).slice(-530));process.exitCode=1}finally{await browser.close()}
})()
