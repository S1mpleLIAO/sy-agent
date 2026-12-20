const {chromium}=require('/pw'),fs=require('fs'),assert=require('assert/strict')
;(async()=>{
const browser=await chromium.launch({headless:true,executablePath:'/usr/bin/chromium-headless-shell',args:['--disable-dev-shm-usage','--disable-background-networking']})
let page,f
try{
page=await browser.newPage({locale:'zh-CN',viewport:{width:1430,height:900}})
page.setDefaultTimeout(3800)
const errors=[]
page.on('pageerror',e=>{console.log('error',e.message.slice(0,120));errors.push(e.message)})
const base='http://192.0.2.10:18384'
const html=fs.readFileSync('/suite/procurement.html','utf8').replace(/{%.*?%}/g,'').replace('{{ sy_origin | e }}',base.replace(':18384',':18385')).replace('{{ sy_upload | e }}','10').replace(/{{.*?}}/g,'test')
const lines=[1,2,3,4,5,6,7,8].map(n=>({n,sourceLine:'s'+n,progress:'未生成',name:'模拟测试'+n,qty:'10件',unit:'件',remaining:'10',spec:'A',code:'WGQA',due:'2026-12-21',allocRev:'abc'}))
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
const calls=[];let confirm=0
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
 if(p.endsWith('.workspace'))return json({message:{user:'测试用户',rows:[],plans:[plan],contracts:{},suppliers:['测试供应商甲','模拟甲','模拟乙'],extensions:[]}})

 if(p.endsWith('agent.confirm')){
    assert.equal(req.postDataJSON().ticket,expired?'renewed':'multi')
    if(!expired){
      expired=true
      return r.fulfill({status:417,headers:{'X-SY-Review-Expired':'1'},json:{_server_messages:JSON.stringify([JSON.stringify({message:'当前账号的预览已失效，请重新查询'})])}})
    }
    confirm++
    return json({message:{plans:accepted}})
 }
 if(p.endsWith('/mcp')){
  const b=req.postDataJSON().params.arguments
  let result={identity:'test',role:'采购员'}
  if(b.method.endsWith('inspect_plan'))result=parsed(b.args.data)
  if(b.method.endsWith('prepare'))result=checked(b.args.data)
  return json({result:{structuredContent:{result}}})
 }
 }
 return r.abort()
})
await page.goto(base+'/procurement?syTask=import')
const picker=page.locator('#sy-file')
assert(await picker.evaluate(e=>e.multiple))
await picker.setInputFiles([...upload,...upload,...upload])
await page.getByText(/请分批上传/).first().waitFor()
await picker.setInputFiles(upload)
const scope=page
const btn=name=>scope.getByRole('button',{name,exact:true}).first()
await btn('检查重复与差异').waitFor()
const batch=scope.locator('[data-k=sheet]')
assert.equal(await batch.count(),4)
await batch.nth(1).selectOption({label:'需求'})
await scope.getByText('表头与采购模板不符',{exact:false}).first().waitFor()
await scope.locator('[data-k=date]').first().fill('2026-12-19')
await btn('检查重复与差异').click()
await scope.getByText(/勾选需核对的差异/).first().waitFor()
await scope.locator('[data-k=confirmed]').first().check()
await scope.getByText(/查看明细 ·/).first().click()
assert.equal(await scope.locator('details[open] td').nth(1).innerText(),'<模拟件>')
await btn('检查重复与差异').click()
await scope.getByText(/已有计划 YY-703/).first().waitFor()
assert.equal(confirm,0)
await btn('返回修改').click()
assert.equal(await scope.locator('[data-k=date]').first().inputValue(),'2026-12-19')
assert.equal(await batch.nth(1).inputValue(),'需求')
await btn('检查重复与差异').click()
await btn('确认批量导入（2 份）').click()
await btn('检查重复与差异').waitFor()
assert(rechecked>=3,'expired preview must re-read selected originals')
assert.equal(confirm,0)
assert.equal(await scope.locator('[data-k=date]').first().inputValue(),'2026-12-19')
assert.equal(await batch.nth(1).inputValue(),'需求')
assert.equal(await scope.locator('[data-k=confirmed]').first().isChecked(),false)
await scope.locator('[data-k=confirmed]').first().check()
await btn('检查重复与差异').click()
await scope.getByText(/YY-701 与 YY-700/).first().waitFor()
await btn('确认按独立需求导入（2 份）').click()
await page.getByText('已导入 2 份计划').waitFor()
await btn('选择明细').waitFor()
assert.equal(confirm,1);assert.equal(errors.length,0)
console.log('PASS multi-file, sheet switch, metadata review, invalid/duplicate skipped, return, one approval, receipt')
}catch(e){console.log(e.message.slice(0,380));console.log((await page.locator('body').innerText({timeout:1200})).slice(-520));process.exitCode=1}finally{await browser.close()}
})()
