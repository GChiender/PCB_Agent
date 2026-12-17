const {chromium}=require('playwright');
const path=require('path'),fs=require('fs'),assert=require('node:assert/strict');
const {pathToFileURL}=require('url');
const tmp=fs.mkdtempSync(path.join(require('os').tmpdir(),'hub-view-')), d=tmp+'/render/', root=path.resolve(process.argv[2]||'.');
fs.mkdirSync(d);console.log('screenshots',d);
(async()=>{
 const b=await chromium.launch({executablePath:process.env.HUB_CHROMIUM || undefined,headless:true,args:['--disable-gpu']})
 try{
  const p=await b.newPage({viewport:{width:1400,height:1000},deviceScaleFactor:1});
  const errs=[],req=[];
  p.on('pageerror',e=>errs.push(e.message));p.on('console',e=>{if(e.type()==='error')errs.push(e.text().slice(0,150))});
  p.on('request',e=>{if(e.url().startsWith('http'))req.push(e.url())})
  await p.goto(pathToFileURL(root+'/index.html').href);
  await p.evaluate(()=>document.fonts.ready);
  console.log('initial',errs)
  p.setDefaultTimeout(4200);
  const $=s=>p.locator(s), click=async s=>$(s).first().click(), get=s=>$(s).innerText();
  const save=async(name,sel)=>sel?$(sel).screenshot({path:d+name+'.png'}):p.screenshot({path:d+name+'.png'});
  await save('home');
  const matrix={};
  for(let width of [1400,1100,890,768,390,320]){
   await p.setViewportSize({width,height:width<500?845:1030});
   matrix[width]=[];
   for(let mode of ['routes','layers','gaps','model']){
    await click('[data-mode='+mode+']');
    await p.evaluate(()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r))));
    const sizes=await p.evaluate(()=>[document.documentElement.scrollWidth,document.body.scrollWidth,document.getElementById('stage').offsetHeight]);
    if(sizes[0]>width||sizes[1]>width){console.log('overflow',width,mode,sizes);errs.push([width,mode,sizes])}
    matrix[width].push(sizes)
    if([1400,390].includes(width))await save(mode+width,'.workbench');
   }
  }
  await p.setViewportSize({width:1350,height:1000});await click('[data-mode=routes]');
  for(let a=0;a<=6;a++){
   await click('[data-port="'+a+'"]');
   for(let j=0;j<3;j++){
    await click('[data-pair="'+j+'"]');
    assert.equal(await $('.pairData tbody tr').count(),2);
    const x=await get('.pairData');assert(x.includes((a?'P'+a:'UP')+'_'+['TX','RX','D'][j]));
   }
  }
  await $('#pin').fill('83');await click('#locate');assert((await get('#pininfo')).includes('VDD12'));await save('pin83','.workbench');
  await $('#pin').fill('101');await click('#locate');assert((await get('#pininfo')).includes('VSS_EP'));
  await $('#pin').fill('100');await click('#locate');assert((await get('#pininfo')).includes('J1.9'));
  await $('#pin').fill('103');await click('#locate');assert((await get('#pininfo')).includes('请输入'));
  await click('#fit');await click('[data-mode=layers]');
  for(let i=0;i<6;i++){await click('[data-layer="'+i+'"]');assert((await get('#status')).includes('Cu'));if(i===3)await save('l4','.workbench')}
  await click('[data-mode=gaps]');await click('#prev');assert.equal(await $('#issue').inputValue(),'73');await click('#next');
  for (let i=0;i<74;i++){
    await $('#issue').selectOption(String(i));
    const report=await get('#panel .inset');
    assert(report.includes('其中平行')&&report.includes('最小边距'));
    if(i===25)assert(report.includes('3.88 mm'));
  }
  await $('#issue').selectOption('71');assert.equal(await $('#issue').inputValue(),'71');await click('#fit');await click('#center');
  await click('[data-mode=model]');for(let i=0;i<3;i++){await click('[data-model="'+i+'"]');await p.evaluate(async()=>document.getElementById('assembly').decode());assert(await $('#assembly').isVisible())}
  await $('#tol').fill('3');assert((await get('#margin')).includes('-5.7'));
  await $('#tol').fill('1');assert((await get('#margin')).includes('18.3'));
  await click('#stress');assert.equal(await $('.clip').count(),3);await $('#bulk').selectOption({label:'120'});
  for(let i=0;i<7;i++)await click('[data-gate="'+i+'"]');
  await save('power','#power');
  await $('#query').fill('USB14');assert.equal(await $('#noteslist details').count(),1);await click('#USB14 summary');
  await $('#query').fill('没有这条题');assert.equal(await $('#noteslist details').count(),0);
  await $('#query').fill('');while(await $('#more').isVisible())await click('#more');
  assert.equal(await $('details').count(),50);
  for(const s of await $('a').evaluateAll(list=>list.map(a=>a.getAttribute('href'))))if(!/^(https:|#)/.test(s)&&!fs.existsSync(path.join(root,s)))throw new Error('broken link '+s);
  await p.goto(pathToFileURL(root+'/index.html').href+'#USB32');assert(await $('#USB32').getAttribute('open')!==null);
  assert.deepEqual(req,[]);assert.deepEqual(errs,[]);
  console.log('passed',JSON.stringify(matrix));
  fs.writeFileSync(path.join(tmp,'ui.json'),JSON.stringify({engine:'Chromium '+b.version(),widths:Object.keys(matrix).map(Number),modes:4,channel_views:21,pin_checks:[83,101,100,103],layers:6,issues:74,models:3,gates:7,lesson_count:50,network:req.length,console_errors:errs.length},null,2)+'\n')
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exit(1)})
