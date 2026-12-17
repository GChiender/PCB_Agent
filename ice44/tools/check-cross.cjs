// Additional tests for the private R6 terminal/plane overlay. No remote origins.
const assert=require('node:assert/strict');
const path=require('node:path');
const {pathToFileURL}=require('node:url');

async function verify(page) {
  const paint=()=>page.evaluate(()=>new Promise(done=>requestAnimationFrame(()=>requestAnimationFrame(()=>done()))));
  const click=async sel=>{await page.locator(sel).first().click();await paint()};
  const text=sel=>page.locator(sel).innerText();
  const query=async term=>{
    await page.fill('#search',term);await page.press('#search','Enter');
    await page.waitForFunction(()=>document.querySelector('#search').value===''
      ||document.querySelector('#message').textContent.includes('没有找到'));
    await paint();
  };
  const stats=await page.evaluate(()=>({
    pages:D.pinMapPages,terms:Object.keys(D.terminals).length,planes:D.layers.reduce((n,s)=>n+s.owners.length,0),
    nets:typeof terminalGroups==='undefined'?0:terminalGroups.size
  }));
  assert.deepEqual(stats,{pages:43,terms:34292,planes:['R11','R12'].includes(await page.evaluate(()=>D.mode))?7990:8131,nets:5837});
  await query('C2836.1');
  assert.equal(await text('#active'),'C2836.1');
  assert.match(await text('#details'),/第 28 页/);
  await query('ME99.3');
  assert.equal(await text('#active'),'ME99.3');
  assert.match(await text('#details'),/SG/);
  assert.match(await text('#details'),/12,961/);
  await click('#layers [data-layer="2"]');
  await page.waitForFunction(()=>document.documentElement.dataset.painted==='2');
  assert.equal(await text('#active'),'ME99.3');
  assert.match(await text('#details'),/第 43 页/);
  assert.match(await text('#details'),/L01 – L44/);
  assert.ok(await page.evaluate(()=>D.layers[1].owners.includes('SG') && finding.kind==='terminal'));
  if (process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,(await text('#revision'))+'-SG.png')});
  await click('#pinNext');
  assert.notEqual(await text('#active'),'ME99.3');
  assert.match(await text('#details'),/12,961/);
  await query('ANONPART63517.1');
  assert.match(await text('#details'),/ANON_72125/);
  assert.ok(await page.locator('#pinNext').isDisabled());
  await query('XP0R8V_TH6_VDDC');
  assert.match(await text('#details'),/1,356/);
  await query('U1.EG113');
  assert.equal(await text('#active'),'TSC00_TD0');
  await click('#terminalLinks summary');
  await click('#terminalLinks .contactJump');
  assert.equal(await text('#active'),'U1.EG113');
  assert.match(await text('#details'),/第 12 页/);
  await click('#pinNext');
  assert.equal(await text('#active'),'J17.A2');
  await click('#pinPair');
  assert.equal(await text('#active'),'TSC00_TD0');
  await query('C2836');
  await click('#terminalLinks summary');
  assert.equal(await page.locator('#terminalLinks .contactJump').count(),2);
  await query('TSC00_TD0');
  await click('#all');
  const revision=await text('#revision');
  if(await page.evaluate(()=>Boolean(D.clockIndex))){
    await query('U25.3');
    assert.match(await text('#details'),/时钟/);
    assert.equal(await page.locator('.stageClock').count(),6);
    const nets=new Set();
    for(const [i,label]of ['U25.3','R582.1','R582.2','C2551.1','C2551.2','U1.DF100'].entries()){
      await click('#stage'+i);
      assert.equal(await text('#active'),label);
      nets.add(await page.evaluate(()=>finding.wire));
    }
    assert.equal(nets.size,3);
    stats.clock_segments=await page.evaluate(()=>Object.keys(D.clockIndex).length);
    assert.equal(stats.clock_segments,96);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,revision+'-clock.png')});
  }
  if(['R7','R8','R9','R10','R11','R12'].includes(revision)){
    await query('U1.E99');
    await page.waitForFunction(()=>document.documentElement.dataset.painted==='1');
    await paint();
    assert.match(await text('#details'),/0.1524/);
    const a=await page.locator('#board').screenshot();
    await click('#showPatch');
    const b=await page.locator('#board').screenshot();
    assert(!a.equals(b));
    await click('#showPatch');
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,revision+'-patch.png')});
    stats.patch='U1.E99';
  }
  if(['R8','R9','R10','R11','R12'].includes(revision)){
    await click('#inspect');
    await page.locator('.caseLink').nth(1).click();await paint();
    await page.waitForFunction(()=>document.documentElement.dataset.painted==='5');
    assert.match(await text('#details'),/0.080641 mm/);
    assert.ok(await page.evaluate(()=>s>base*95));
    const coords=await page.evaluate(()=>finding.xy);
    await click('#pciEarlier');
    assert.match(await text('#details'),/第 7 版/);
    assert.notDeepEqual(await page.evaluate(()=>finding.xy),coords);
    await click('#pciCurrent');
    assert.deepEqual(await page.evaluate(()=>finding.xy),coords);
    stats.pci_comparisons=await page.evaluate(()=>D.margins.filter(r=>r.pcie).length);
    assert.equal(stats.pci_comparisons,6);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,revision+'-dimension.png')});
  }
  if(['R9','R10','R11','R12'].includes(revision)){
    await query('TH6_IPROC_G_MDC_7');
    await page.waitForFunction(()=>document.documentElement.dataset.painted==='28');
    if(revision!=='R9')await click('#beforeMove');
    assert.match(await text('#details'),/0.125476/);
    await click('#afterMove');assert.match(await text('#details'),/0.148082/);
    await click('#plane27');await page.waitForFunction(()=>document.documentElement.dataset.painted==='27');
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,revision+'-change.png')});
    stats.width=0.1143;
  }
  if(['R11','R12'].includes(revision)){
    await query(await page.evaluate(()=>D.nonfunctional[0]));
    assert.equal(await page.locator('.missingRings button').count(),10);
    await click('#ring24');
    await page.waitForFunction(()=>document.documentElement.dataset.painted==='24');
    assert.equal(await page.getAttribute('#ring24','aria-pressed'),'true');
    assert.match(await text('#details'),/无独立铜环/);
    if(revision==='R12'){
      stats.mask=await page.evaluate(()=>D.nativeMasks);
      assert.deepEqual(stats.mask,{omitted:94360,excluded:36506,contacts:829893});
      assert.match(await text('#details'),/原生逐层/);
    }
    await query('DOT-207');
    await click('#dryNext');assert.equal(await text('#active'),'DOT-1');
    await click('#dryPrev');assert.equal(await text('#active'),'DOT-207');
    const sizes=await page.evaluate(()=>[D.dryPoints.length,Object.keys(D.removedShapes).length,D.layers.reduce((n,r)=>n+r.count,0)]);
    assert.deepEqual(sizes,[207,141,7990]);
    for(const name of ['L134','PR611']){
       await click('#inspect');await click('#feed'+name);assert.match(await text('#details'),/0.6580632/);
       await click('#showFeedPin');assert.equal(await page.evaluate(()=>finding.kind),'terminal');
    }
    stats.points=sizes;
    await query("V271716");assert.match(await text("#details"),/0.151915/);
    assert.match(await text("#details"),/4 ± 2 mil/);
    assert.match(await text("#details"),/0.0508 – 0.1524 mm/);
    await click("#closestRecess");await page.waitForFunction(()=>document.documentElement.dataset.painted==="12");
    await click("#protectedRecess");await page.waitForFunction(()=>document.documentElement.dataset.painted==="5");
    await query("BD-95");assert.equal(await text("#active"),"BD-95");
    await click("#nextRecess");assert.equal(await text("#active"),"BD-1");
    await click("#rearRecess");await page.waitForFunction(()=>document.documentElement.dataset.painted===String(finding.layer));
    assert.equal(await page.evaluate(()=>z>=27),true);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,revision+"-recess.png")});
    await click("#lastRecess");assert.equal(await text("#active"),"BD-95");
    stats.recess=await page.evaluate(()=>[Object.keys(D.recess).length,D.expanded.length]);
    assert.deepEqual(stats.recess,[4330,95]);
  }
  if(revision==='R12'){
    await query("TSC07_RD4P");
    stats.sections=await page.evaluate(()=>D.pairs.reduce((n,p)=>n+p.delta.profile.length,0));
    assert.equal(stats.sections,135377);
    await click("#pairPlot summary");
    assert.match(await text("#deltaRead"),/-0.835516/);
    await click("#peakAt");
    await page.waitForFunction(()=>document.documentElement.dataset.painted==="20");
    assert.equal(await page.evaluate(()=>Number($("station").value)),231);
    assert.ok(await page.evaluate(()=>s>base*90&&markStation.i===231&&
      Math.abs(cx-(selected.delta.peak_p[0]+selected.delta.peak_n[0])/2)<.00001));
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"R12-peak.png")});
    await page.press("#station","Home");await paint();
    assert.match(await text("#deltaRead"),/-0.694898/);
    assert.equal(await page.evaluate(()=>markStation.i),0);
    await page.press("#station","ArrowRight");await paint();
    assert.equal(await page.evaluate(()=>markStation.i),1);
    await click("#pairPlot summary");
    assert.ok(await page.evaluate(()=>markStation===null));
    await click('#modes [data-mode="old"]');
    assert.equal(await page.locator('#pairPlot').count(),0);
    await click('#modes [data-mode="draw"]');
    await query('TSC00_TD0');
    await click('#pairPlot summary');
    await click('#peakAt');
    await page.waitForFunction(()=>document.documentElement.dataset.painted==="5");
    assert.match(await text('#deltaRead'),/0.162882/);
    assert.equal(await page.evaluate(()=>markStation.i),20);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"R12-interior.png")});
    await click('#wholePair');
    assert.ok(await page.evaluate(()=>s<base*76));
    await click('#density');
    assert.equal(await page.locator('#fillLevels button').count(),44);
    await click('#cu18');
    assert.match(await text('#fillMean'),/15.66%/);
    await page.press('#heat','Home');
    await page.press('#heat','ArrowUp');await page.press('#heat','ArrowRight');
    assert.match(await text('#cellKey'),/CU-18.2.2/);
    const box=await page.locator('#heat').boundingBox();
    await page.mouse.click(box.x+box.width-2,box.y+1);await paint();
    assert.match(await text('#cellKey'),/CU-18.37.27/);
    await click('#useCell');
    await page.waitForFunction(()=>document.documentElement.dataset.painted==="18");
    assert.deepEqual(await page.evaluate(()=>[cx,cy,finding.kind]),[365,262.5,'tile']);
    await query('CU-5.19.14');
    assert.equal(await text('#active'),'CU-5.19.14');
    assert.ok(await page.evaluate(()=>z===5&&cx===185&&cy===135));
    await click('#cellDialog');
    assert.match(await text('#cellKey'),/CU-5.19.14/);
    assert.equal(await page.getAttribute('#cu5','aria-pressed'),'true');
    stats.cells=await page.evaluate(()=>Object.values(D.fill.grid).flat(2).length);
    assert.equal(stats.cells,43956);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"R12-density.png")});
    await page.setViewportSize({width:320,height:740});await paint();
    assert.ok(await page.evaluate(()=>$('densityPanel').scrollWidth<=$('densityPanel').clientWidth));
    await page.press('#heat','End');await page.press('#heat','ArrowRight');
    assert.match(await text('#cellKey'),/CU-5.37.27/);
    await page.press('#heat','Escape');
    await page.setViewportSize({width:1440,height:900});await paint();
    await query('CU-25');assert.match(await text('#fillMean'),/93.56%/);
    assert.ok(await page.locator('#densityPanel').isVisible());await click('#closeMap');
    await query('WEB-27');
    assert.equal(await text('#active'),'WEB-27');
    assert.match(await text('#details'),/0\.203200/);
    assert.equal(await page.locator('#drillProfile [data-zone]').count(),2);
    await click('#webPrevious');
    assert.equal(await text('#active'),'WEB-26');
    await click('#webChange');
    assert.equal(await text('#active'),'WEB-X-26');
    await query('WEB-X-12');assert.equal(await text('#active'),'WEB-X-12');
    await page.waitForFunction(()=>document.documentElement.dataset.painted==='12');
    assert.match(await text('#details'),/0\.295148/);
    assert.equal(await page.locator('#drillProfile [data-enlarged]').count(),2);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"R12-web.png")});
    stats.webs=await page.evaluate(()=>['closest','foreign','cuts'].map(f=>Object.keys(D.webs[f]).length));
    assert.deepEqual(stats.webs,[44,44,44]);
    for(const key of ['BD-1','BD-95']){
      await query(key);
      assert.equal(await text('#active'),key);
      assert.equal(await page.locator('#drillProfile [data-zone]').count(),2);
      assert.equal(await page.locator('#drillProfile [data-enlarged]').count(),1);
    }

    await query("CORE-16A");
    assert.equal(await text("#active"),"PL3220.3");
    assert.match(await text("#details"),/16A1B/);
    await click("#powerNext");assert.equal(await text("#active"),"PL3053.3");
    await click("#powerPrev");assert.equal(await text("#active"),"PL3220.3");
    await click("#powerDriver");assert.equal(await text("#active"),"PU3217.28");
    await click("#powerOutput");assert.equal(await text("#active"),"PL3220.4");
    await click("#powerCtrl");assert.equal(await text("#active"),"PU2978.55");
    await click("#powerB");assert.equal(await text("#active"),"PL3221.3");
    assert.ok(await page.locator('#powerNext').isDisabled());
    await click("#powerPrev");
    await page.waitForFunction(()=>document.documentElement.dataset.painted==="44");
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"R12-supply.png")});
    await query("CAP-C1762");
    await click("#groundLink");
    assert.equal(await text("#active"),"C1762.1");
    assert.match(await text("#details"),/W1588720/);
    assert.match(await text("#details"),/34/);
    assert.match(await text("#details"),/1.559593/);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,"R12-bypass.png")});
    await click("#capVia");assert.equal(await text("#active"),"V256841");
    await click("#tapBack");assert.equal(await text("#active"),"C1762.1");
    await click("#capBall");assert.equal(await text("#active"),"U1.BN109");
    await page.waitForFunction(()=>document.documentElement.dataset.painted==="1");
    await click("#tapBack");assert.equal(await text("#active"),"C1762.1");
    await click("#supplyLink");assert.equal(await text("#active"),"C1762.2");
    await query("CAP-PC3226");assert.equal(await text("#active"),"PC3226.1");
    await click("#capBall");assert.equal(await text("#active"),"U1.CA105");
    stats.power=await page.evaluate(()=>[D.power.branches.length,Object.keys(D.power.sites).length,Object.keys(D.power.paths).length]);
    assert.deepEqual(stats.power,[32,561,560]);
  }
  const ids=await page.evaluate(()=>Object.keys(D.drc?.violations||{}).map(k=>1+D.alerts.findIndex(row=>row[0]===k)));
  for(const i of ids){
    await query('DRC-'+i);
    assert.equal(await text('#active'),'DRC-'+i);
    assert.equal(await page.evaluate(()=>finding.kind),'alarm');
    await click('#alarmNext');await click('#alarmPrev');
    assert.equal(await text('#active'),'DRC-'+i);
    if(revision==='R12')assert.equal(await page.locator('#drillProfile [data-zone]').count(),2);
    if(process.env.SHOTS)await page.screenshot({path:path.join(process.env.SHOTS,revision+'-alarm-'+i+'.png')});
  }
  if(ids.length){
    stats.alerts=await page.evaluate(()=>D.alerts.length);
    assert.equal(stats.alerts,await page.evaluate(()=>D.drc.total));
  }
  return stats;
}
module.exports=verify;
if (require.main===module) (async()=>{
  const b=await require('playwright').chromium.launch({headless:true,executablePath:process.env.CHROME});
  const p=await b.newPage({viewport:{width:1440,height:900}});
  const errors=[];
  p.on('pageerror',e=>errors.push(e.message));
  p.on('request',r=>{if(!r.url().startsWith('file:'))errors.push(r.url())});
  try{
    await p.goto(pathToFileURL(path.resolve(process.argv[2])).href);
    await p.waitForSelector('html[data-ready="R6"],html[data-ready="R7"],html[data-ready="R8"],html[data-ready="R9"],html[data-ready="R10"],html[data-ready="R11"],html[data-ready="R12"]',{state:'attached'});
    console.log(await verify(p));
    assert.deepEqual(errors,[]);
  }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
