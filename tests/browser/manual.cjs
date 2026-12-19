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

 if(p.endsWith('/mcp')){
 const body=req.postDataJSON(),method=body.params?.arguments?.method||''
 calls.push(method)
 let result={identity:'test',role:'采购员'}
 if(method.endsWith('recommend_suppliers')){
    result=lines.map(({n})=>({n,review:n===3?'hash':'',flags:n===3?[{reason:'需要复核'}]:[],
       bulkVendor:[1,4,5,6,7].includes(n)?'测试供应商甲':'',defaultVendor:n===7?'测试供应商甲':'',
       options:[{vendor:'测试供应商甲',count:85,last:'2026-12-02',kind:n===7?'exact':'no_spec'},...(n===2?[{vendor:'模拟乙',count:1,kind:'no_spec',last:'2026-12-01'}]:[])],
       possible:n===8?[{id:'TZ-123',vendor:'测试供应商甲',item:'模拟件',qty:'10件'}]:[]}))
 }
 if(method.endsWith('prepare')){
    const b=body.params.arguments.args.data.batches[0]
    assert.equal(b.parts['1'].bulk,true)
    assert.equal(b.parts['4'].bulk,false)
    assert.equal(b.parts['7'].bulk,true)
    assert.equal(b.vendors['1'],'测试供应商甲')
    assert.equal(b.vendors['4'],'模拟甲')
    assert.equal(b.vendors['7'],'测试供应商甲')
    result={warnings:['同日相似需求，模拟计划甲第1行和乙第2行。请核对后分别生成。'],ticket:'test',summary:[]}
 }
 return json({result:{structuredContent:{result}}})
 }
 }
 return r.abort()
})
await page.goto(base+'/procurement?syTask=generate&no=YY-900001')
await page.getByText('查询供应商与已有台账',{exact:true}).click()
const button=page.locator('#sa-adopt')
await button.waitFor()
const card=n=>page.locator('.sa-card').nth(n-1),field=n=>card(n).locator('.sa-v').first()
assert.equal(await field(1).inputValue(),'')
assert.equal(await field(7).inputValue(),'测试供应商甲')
assert.equal(await button.innerText(),'一键采用推荐（4）')
await field(4).fill('模拟甲')
await card(5).locator('.sa-use').uncheck()
await card(6).locator('.sa-split').click()
await card(1).locator('.sa-q').fill('6')
assert.equal(await button.innerText(),'一键采用推荐（1）')
await button.click()
assert.equal(await field(1).inputValue(),'测试供应商甲')
assert.equal(await card(1).locator('.sa-q').inputValue(),'6')
for(const i of [2,3,5,6,8])assert.equal(await field(i).inputValue(),'')
assert.equal(await field(4).inputValue(),'模拟甲')
assert.equal(await card(6).locator('.sa-part').count(),2)
assert.equal(await button.isDisabled(),true)
for (const i of [2,3,6,8])await card(i).locator('.sa-use').uncheck()
await card(1).locator('.sa-q').fill('10')
await page.getByText('预览入账清单',{exact:true}).click()
await page.getByText('确认生成与关联',{exact:true}).waitFor()
assert(await page.getByText('同日相似需求，模拟计划甲第1行和乙第2行。请核对后分别生成。',{exact:true}).isVisible(),'预览应显示批内相似需求')
assert(calls.some(s=>s.endsWith('recommend_suppliers'))&&calls.some(s=>s.endsWith('prepare')))
assert.equal(errors.length,0)
console.log('PASS Manual selection and preview: one click, exact prefill, skipped duplicate/conflict/multiple/unchecked/split, preserves quantity and manual vendor')
}catch(e){console.log(e.message.slice(0,380));console.log((await page.locator('body').innerText({timeout:1200})).slice(-520));process.exitCode=1}finally{await browser.close()}
})()
