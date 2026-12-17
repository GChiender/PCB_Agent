const fs=require('node:fs'),path=require('node:path');
const {pathToFileURL}=require('node:url');
const {createHash}=require('node:crypto');
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const sha=x=>createHash('sha256').update(x).digest('hex');
const [source,dest]=process.argv.slice(2);
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME||undefined,headless:true});
 try{
  const p=await browser.newPage({viewport:{width:1440,height:930}});
  p.setDefaultTimeout(60000);
  const aborted=[],errors=[];
  const file=pathToFileURL(path.resolve(source)).href;
  p.on('pageerror',e=>{console.error(e);errors.push(e.message)});
  await p.route('**/*',r=>{if(r.request().url()===file)return r.continue();aborted.push(r.request().url());return r.abort()});
  const paint=()=>p.evaluate(()=>new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(()=>ok()))));
  const click=async id=>{await p.locator('#'+id).first().click();await paint()};
  const read=id=>p.locator('#'+id).innerText();
  const shots={};
  const snap=async key=>{
    const png=await p.screenshot({path:path.join(dest,key+'.png')});
    shots[key]=sha(png);
  };
  await p.goto(file);await p.waitForFunction(()=>document.documentElement.dataset.ready);
  assert.equal(await p.evaluate(()=>document.documentElement.dataset.ready),'R8',await read('notice'));
  await snap('start');
  const metadata=await p.evaluate(()=>{
    const ctx=C.getContext('webgl2');
    const pixels=new Uint8Array(C.height*C.width*4);
    ctx.readPixels(0,0,C.width,C.height,ctx.RGBA,ctx.UNSIGNED_BYTE,pixels);
    const opaque=pixels.filter((c,i)=>i%4===3&&c===255).length/(C.width*C.height);
    const names=Array.from($('list').children,e=>e.dataset.ref);
    const csv=decodeURIComponent($('table').href.split(',')[1]).split('\r\n');
    return {opaque,ids:names.length,csv:csv.length-1,matched:D.mounts.every((q,i)=>q.refdes===names[i]&&csv[i+1].split(',')[0]===q.refdes),model:D.solid.sha256,source:D.source,triangles:D.solid.triangles};
  });
  assert(metadata.opaque>.25&&metadata.opaque<.9);
  assert(metadata.matched&&metadata.ids===90&&metadata.csv===90);
  assert.equal(metadata.model,require('../evidence/solid.json').sha256);
  await click('top');await snap('front');
  await click('skin');await snap('bare');
  assert.equal(await read('face'),'板体');
  await click('bottom');await click('skin');await snap('reverse');
  assert((await read('face')).includes('L44'));
  await click('top');
  const [x,y]=await p.evaluate(()=>projection().point(D.mounts.find(row=>row.refdes==='ME43')));
  await p.locator('#board').click({position:{x,y}});await paint();
  assert.equal(await read('ref'),'ME43');
  await p.fill('#find','p78852');await p.press('#find','Enter');await paint();
  assert.equal(await read('ref'),'ME21');
  assert((await read('props')).includes('+0.0038'));
  await click('iso');await snap('closeup');
  await p.fill('#find','');
  const counts=[];
  for(const key of ['wired','free','-0.0102','-0.0036','+0.0036','+0.0038']){
    await p.selectOption('#group',key);
    counts.push(await p.locator('#list button').count());
  }
  assert.deepEqual(counts,[8,82,4,8,14,64]);
  await p.selectOption('#group','-0.0102');await click('list button');await click('skin');
  await snap('mount');await click('home');assert.equal(await read('factor'),'1.0×');
  await p.press('#board','ArrowRight');await paint();
  assert((await p.evaluate(()=>heading))>-.4);
  await p.press('#board','0');
  for(const width of [1080,871,736,720,420,375,320]){
    await p.setViewportSize({width,height:810});await paint();
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth &&
      Array.from(document.querySelectorAll('nav,header,.paper,aside,dl,article')).every(e=>e.scrollWidth<=e.clientWidth+1)),String(width));
    if(width===375)await snap('phone');
  }
  assert.deepEqual(errors,[]);assert.deepEqual(aborted,[]);
  assert.equal(new Set(Object.values(shots)).size,Object.keys(shots).length);
  console.log(JSON.stringify({...metadata,file:sha(fs.readFileSync(source)),counts,shots,external:0,release:'BLOCKED'},null,2));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
