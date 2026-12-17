// Optional headless inspection. Run with Playwright and a Chromium build you trust.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {pathToFileURL} = require('node:url');
const {chromium} = require('playwright');
async function check(browser,file,mode) {
  const p=await browser.newPage({viewport:{width:1440,height:900}});
  const errors=[],external=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,160))});
  p.on('request',r=>{if(!r.url().startsWith('file:'))external.push(r.url())});
  p.setDefaultTimeout(20000);
  const click=s=>p.locator(s).first().click();
  const text=s=>p.locator(s).first().innerText();
  const paint=()=>p.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))));
  await p.goto(pathToFileURL(path.resolve(file)).href);
  await p.waitForSelector('html[data-ready="'+mode+'"]',{state:'attached'});
  assert.equal(await p.locator('#layers button').count(),44);
  const inspect=mode!=='R2';
  const total=['R6','R7','R8','R9','R10','R11','R12'].includes(mode)?52:mode==='R5'?45:0;
  const query=async key=>{await p.fill('#search',key);await p.press('#search','Enter');await paint()};
  const coverage=await p.evaluate(()=>{
    const checks=[];
    for(const p of D.pairs){
      checks.push(index.get(p.id)===p.id && index.get(p.p.net)===p.id && index.get(p.n.net)===p.id &&
        p.p.length>0 && p.n.length>0 && (!study||[p.p,p.n].every(n=>index.get(n.a)===p.id && index.get(n.b)===p.id)));
    }
    return checks.filter(Boolean).length;
  });
  assert.equal(coverage,1024);
  const a=await text('#active');
  await click('#next');assert.notEqual(await text('#active'),a);
  await click('#prev');assert.equal(await text('#active'),a);
  await click('#fitPair');await paint();assert.notEqual(await text('#factor'),'1.0×');
  await click('#home');await paint();assert.equal(await text('#factor'),'1.0×');
  const shots=[];
  for(const key of ['old','draw','both']){
    await click('[data-mode="'+key+'"]');await paint();
    shots.push(await p.locator('#board').screenshot());
  }
  assert(!shots[0].equals(shots[1])&&!shots[2].equals(shots[1]));
  for(let i=1;i<=44;i++){
    await click('[data-layer="'+i+'"]');await paint();
    assert.ok((await text('#layerName')).startsWith('L'+String(i).padStart(2,'0')));
    if(total){
      await p.waitForFunction(z=>document.documentElement.dataset.painted===String(z),i);await paint();
    }
    const pixels=await p.evaluate(()=>{
      const c=document.getElementById('board'),d=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
      let n=0,ink=0;
      for(let k=0;k<d.length;k+=4*23){
        n+=d[k+3]>0;
        ink+=d[k+3]>0 && d[k]+d[k+1]+d[k+2]>160;
      }
      return [n,ink];
    });
    assert(pixels[0]>5000 && pixels[1]>100,'empty layer '+i);
    if(inspect)assert.match(await text('#layerInfo'),/铜区/);
  }
  await click('#all');
  if(inspect){
    for(const term of ['tsc00_td0p','J17.A2','U1.EG113']){
      await query(term);assert.equal(await text('#active'),'TSC00_TD0');
    }
    await query('ME103');assert.match(await text('#details'),/0.22/);
    await query('J17');assert.match(await text('#details'),/ULTRAPASS/);
    await query('TSC63_RD7N');assert.equal(await text('#active'),'TSC63_RD7');
    assert.match(await text('#details'),/←/);
  }else{
    await query('U1.EG113');assert.match(await text('#message'),/没有找到/);
    await query('P64_L7_RX');assert.equal(await text('#active'),'P64_L7_RX');
  }
  await click('#inspect');assert.ok(await p.locator('#report').isVisible());
  if(total){
    assert.equal(await p.locator('.caseLink').count(),total);
    for(let pos=0;pos<total;pos++){
      if(!await p.locator('#report').isVisible())await click('#inspect');
      const btn=p.locator('.caseLink').nth(pos);
      const target=Number((await btn.innerText()).slice(1,3));
      await btn.click();
      await p.waitForFunction(z=>document.documentElement.dataset.painted===String(z),target);
      await paint();
      assert.match(await text('#message'),/投影|净距|退让/);
      if(['R6','R7','R8','R9','R10','R11','R12'].includes(mode)&&pos===0)assert.match(await text('#details'),/0.582702 mm/);
      if(['R6','R7','R8','R9','R10','R11','R12'].includes(mode)&&pos>0&&pos<7)assert.match(await text('#details'),/加密弦近似/);
      assert(await p.evaluate(()=>finding && finding.layer===z && Math.abs(cx-finding.xy[0])<1e-5 &&
         Math.abs(cy-finding.xy[1])<1e-5 && cache.has(z)));
      if(process.env.SHOTS && [0,3,24,43].includes(pos))
        await p.screenshot({path:path.join(process.env.SHOTS,mode+'-review-'+pos+'.png')});
      assert.notEqual(await text('#factor'),'1.0×');
    }
    await click('#inspect');
  }
  await p.keyboard.press('Escape');assert.ok(!await p.locator('#report').isVisible());
  await click('#all');await click('#home');await paint();
  let vias=0,map=null;
  if(['R6','R7','R8','R9','R10','R11','R12'].includes(mode)&&await p.evaluate(()=>Boolean(D.drillInfo))){
    vias=await p.evaluate(()=>viaIndex.size);
    assert.equal(vias,55673);
    assert.equal(await p.evaluate(()=>D.drillInfo.reduce((n,v)=>n+v[3].length,0)),94360);
    assert.equal(await p.evaluate(()=>Object.values(D.projection).flat().length),1242);
    await query('U1.EG113');
    assert.match(await text('#details'),/第 2 页/);
    assert.equal(await p.locator('#details .holeJump').count(),8);
    await click('.launch:has(.launchGrid) summary');await click('#details .holeJump');await paint();
    assert.match(await text('#details'),/TSC00_TD0P/);
    await click('#backToPair');
    assert.equal(await text('#active'),'TSC00_TD0');
    await query(await p.evaluate(()=>D.nonfunctional[0]));
    await click('[data-layer="5"]');await paint();
    await p.waitForFunction(()=>document.documentElement.dataset.painted==='5');
    assert.match(await text('#details'),/无独立铜环/);
    const before=await p.locator('#board').screenshot();
    await click('#profileToggle');await paint();
    assert.match(await text('#details'),/统一盘径/);
    assert(!before.equals(await p.locator('#board').screenshot()));
    await click('#profileToggle');
    if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,mode+'-collar.png')});
    await click('[data-layer="44"]');await paint();
    assert.match(await text('#details'),/跨度之外/);
    await query(await p.evaluate(()=>Object.keys(D.projection)[0]));
    const nextVia=await p.evaluate(()=>D.projection[finding.label][0]);
    await click('#details .holeJump');
    assert.equal(await text('#active'),nextVia);
    await click('#all');await query('TSC00_TD0');await click('#home');
  }
  const sizes=[[1440,900],[1024,768],[820,1180],[768,1024],[390,844],[320,740]];
  for(const [width,height] of sizes){
    if(mode==="R12" && !await p.evaluate(()=>$("pairPlot").open))await click("#pairPlot summary");
    await p.setViewportSize({width,height});await paint();
    const result=await p.evaluate(()=>{
      const elems=[document.documentElement,...document.querySelectorAll('aside,main,#details,header,.toolbar')];
      const clipped=elems.filter(e=>e.scrollWidth>e.clientWidth+1).map(e=>e.id||e.tagName);
      return {clipped,board:document.querySelector('canvas').clientHeight};
    });
    assert.deepEqual(result.clipped,[],mode+' width '+width+' '+result.clipped);
    assert(result.board>=260);
    if(process.env.SHOTS)await p.screenshot({path:path.join(process.env.SHOTS,mode+'-'+width+'.png'),fullPage:true});
  }
  if(['R6','R7','R8','R9','R10','R11','R12'].includes(mode) && await p.evaluate(()=>Boolean(D.terminals))){await p.setViewportSize({width:1440,height:900});await paint();map=await require('./check-cross.cjs')(p);}
  await p.close();assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  return {mode,vias,map,review_positions:total,covered_pairs:coverage,layers:44,modes:3,errors,external,sizes};
}
(async()=>{
 const b=await chromium.launch({headless:true,executablePath:process.env.CHROME||undefined});
 const evidence={engine:b.version(),runs:[]};
 try{
  for(const [i,key]of ['R2','R3F','R5','R6','R7','R8','R9','R10','R11','R12'].entries()){
    const file=process.argv[i+2];
    if(file)evidence.runs.push(await check(b,file,key));
  }
  assert(evidence.runs.length>0);
  console.log(JSON.stringify(evidence,null,2));
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
