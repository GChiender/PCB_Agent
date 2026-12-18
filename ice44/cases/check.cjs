// Run on the local reader. No remote documents or user profile are opened.
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {pathToFileURL,fileURLToPath}=require("node:url");
const {chromium}=require("playwright");

(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME||undefined,headless:true});
 try{
  const tab=await browser.newPage({offline:true,acceptDownloads:true});
  const err=[],requests=[];
  tab.on("console",m=>{if(m.type()==="error")err.push(m.text())});
  tab.on("pageerror",e=>err.push(e.message));
  tab.on("request",r=>{if(!r.url().startsWith("file:"))requests.push(r.url())});
  const launch=pathToFileURL(path.join(__dirname,"index.html")).href;
  await tab.goto(launch);
  const metrics=await tab.evaluate(()=>{
    const links=[],bad=[],mismatch=[];
    let tests=0;
    for(const c of Object.values(bank)){
      change(c.id);
      if(!byId("case").textContent.includes(c.repair)||!byId("case").textContent.includes(c.test))
        bad.push(c.id);
      links.push(...[...document.querySelectorAll("a")].map(a=>a.href));
      for(const s of ["wrong","right","test","repair"]){
        if(lookup(c[s])[0]?.id!==c.id)mismatch.push([s,c.id]);
        tests++;
      }
      for(const k of ["wrong","failed","matched","right","unknown"]){
        document.querySelector('[data-state="'+k+'"]').click();
        if(!byId("outcome").textContent.includes(states[k].status)||
           states[k].release!=="BLOCKED"||states[k].signoff)bad.push([k,c.id]);
      }
    }
    for(const id of Object.keys(misreads)){
      change("miss-"+id);
      if(!byId("case").textContent.includes(misreads[id].solution))bad.push(id);
      change(id);
      if(lookup(misreads[id].retry)[0]?.id!==id)bad.push(id);
    }
    for(const r of revisions){
      change("R"+r.revision);
      links.push(...[...document.querySelectorAll(".recap a")].map(a=>a.href));
      if(!byId("case").textContent.includes(r.reason))bad.push(r.revision);
    }
    return {links,bad,mismatch,tests};
  });
  assert.deepEqual(metrics.bad,[]);
  assert.deepEqual(metrics.mismatch,[]);
  assert.equal(metrics.tests,400);
  const local=[...new Set(metrics.links.filter(s=>s.startsWith("file:")))];
  for(const target of local){
   const f=fileURLToPath(target);
   assert.ok(f.startsWith(path.dirname(__dirname)+path.sep)&&fs.statSync(f).isFile(),target);
  }
  assert.equal(metrics.links.filter(u=>/^https:\/\//.test(u)||u.startsWith("file:")).length,metrics.links.length);
  const result={browser:browser.version(),widths:[],cases:100,choices:500,fields:metrics.tests,
                localFiles:local.length,revisions:9,misses:13,requestedOutside:requests,errors:err};
  const click=s=>tab.locator(s).first().click({timeout:3000});
  const id=()=>tab.locator(".meta code").last().textContent();
  const check=async(w,name)=>{
   const dims=await tab.evaluate(()=>({width:document.documentElement.scrollWidth,
      clipped:[...document.querySelectorAll(".hit,h1,h2,p,.branch,.sources,.versions,.step,.trace,button.pill,.chooser")]
        .filter(e=>e.clientWidth&&e.scrollWidth>e.clientWidth+2).map(e=>e.className||e.tagName)}));
   assert.equal(dims.width,w);
   assert.deepEqual(dims.clipped,[],name+" / "+w);
   if(process.env.SHOTS&&[1440,390,768].includes(w)){
     await tab.screenshot({path:path.join(process.env.SHOTS,`cases-${name}-${w}.png`),fullPage:true});
   }
  };
  for(const width of [1440,1280,1100,972,920,820,768,760,520,420,390,320]){
   await tab.setViewportSize({width,height:900});
   await tab.goto(launch+"#C035");
   await click('[data-mode="cases"]');
   await check(width,"pair");
   await click('[data-state="wrong"]');
   await click('[data-state="failed"]');
   assert.ok((await tab.textContent("#outcome")).includes("REWORK"));
   await click('[data-state="matched"]');
   assert.ok((await tab.textContent("#outcome")).includes("REVIEW"));
   await check(width,"fixed");
   await click('[data-mode="replay"]');
   assert.equal(await id(),"C086");
   await click('.ct[data-rev="9"]');
   assert.equal(await id(),"C052");
   await check(width,"drc");
   await click('[data-mode="misses"]');
   assert.equal(await id(),"C024");
   await check(width,"miss");
   await click("[data-retry]");
   assert.equal(await id(),"C024");
   for(const [q,want]of [["U1.E99","C047"],["C077-E","C077"],["ME99.3","C035"],["自动挂载","C099"]]){
     await tab.fill("#query",q);
     await tab.press("#query","Enter");
     assert.equal(await id(),want);
     if(width<=760)assert.equal(await tab.isVisible("#list"),false);
   }
   await check(width,"mount");
   for(const q of ["C999","U1.XZZ9999","<script>ZZ991122</script>"]){
     await tab.fill("#query",q);
     assert.equal(await tab.locator(".hit").count(),0);
     assert.equal(await tab.locator("#save").count(),0);
   }
   await click("#resetEmpty");
   await tab.selectOption("#kind","observed");
   assert.equal(await tab.locator(".hit").count(),21);
   await tab.selectOption("#stage","几何返修");
   assert.ok(await tab.locator(".hit").count()>0);
   await click('[data-target="C047"]');
   await click('[data-state="unknown"]');
   assert.ok((await tab.textContent("#outcome")).includes("HOLD"));
   result.widths.push(width);
  }
  await tab.reload();
  await click('[data-mode="cases"]');
  for(const c of ["wrong","failed","matched"])await click('[data-state="'+c+'"]');
  await click('.related[data-jump="C015"]');
  await tab.goBack();
  assert.equal(await id(),"C035");
  const [download]=await Promise.all([tab.waitForEvent("download",{timeout:5000}),click("#save")]);
  const out=JSON.parse(fs.readFileSync(await download.path(),"utf8"));
  assert.equal(out.scenario.id,"C035");
  assert.deepEqual(out.events.map(e=>e.retest),[null,"failed","matched"]);
  assert.equal(out.release,"BLOCKED");
  assert.equal(out.signoff,false);
  if(process.env.CASE_EXPORT)await download.saveAs(process.env.CASE_EXPORT);
  assert.deepEqual(err,[]);assert.deepEqual(requests,[]);
  console.log(JSON.stringify(result,null,2));
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
