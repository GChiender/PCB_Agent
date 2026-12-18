// Private input is supplied at runtime. The test never writes net names to its report.
const {chromium}=require("playwright");
const {pathToFileURL}=require("node:url");
const path=require("node:path");
const assert=require("node:assert/strict");
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME||undefined});
 try{
  const tab=await browser.newPage({offline:true});
  const errors=[],external=[],widths=[];
  tab.on("pageerror",e=>errors.push(e.message));
  tab.on("console",m=>{if(m.type()==="error")errors.push(m.text())});
  tab.on("request",r=>{if(!r.url().startsWith("file:"))external.push(r.url())});
  await tab.goto(pathToFileURL(path.resolve(process.argv[2])).href);
  const observed=await tab.evaluate(()=>{
    let good=0,has=0,corners=0,walk=0;
    const ids=new Set();
    for(const [key,owners]of records){
      for(const id of owners){
        const t=terminals[id],r=regions[id];
        if(!(t?[id,t.terminal,...Object.keys(t.objects)].includes(key):[id,r.wire].includes(key)))throw Error(key);
        ids.add(id);
      }
      good++;
    }
    for(const id of ids){
       const t=terminals[id],r=regions[id];
       const b=bounds(id);
       if(!(b[0]>=0&&b[1]>=0&&b[2]<=370e6&&b[3]<=265e6&&b[0]<b[2]&&b[1]<b[3]))throw Error(id);
       if(!(t?pinCard(id):copperCard(id)).includes(t?t.terminal:id))throw Error("missing object");
       const help=guidance(t);
       if(!help.includes("复测")||!help.includes("修复"))throw Error("missing case");
       if(t)has+=t.edges.length;
       if(r)corners+=r.rings.reduce((s,x)=>s+x.length,0);
       walk++;
    }
    return {keys:good,contacts:has,vertices:corners,reviewed:walk};
  });
  assert.deepEqual(observed,{keys:3276,contacts:464,vertices:211587,reviewed:1500});
  async function locate(key){
    await tab.fill("#query",key);await tab.press("#query","Enter");
    return tab.evaluate(()=>[chosen,items.length]);
  }
  async function inspect(w,tag){
    const m=await tab.evaluate(()=>{
      const ctx=paper.getContext("2d");
      let colored=0;
      const buf=ctx.getImageData(0,0,paper.width,paper.height).data;
      for(let i=0;i<buf.length;i+=16)if(buf[i]===228&&buf[i+1]===178&&buf[i+2]===100)colored++;
      return {colored,width:document.documentElement.scrollWidth,
        clipped:[...document.querySelectorAll("h1,h2,dd,dt,.controls,.legend,p,button,summary")]
              .filter(el=>el.clientWidth&&el.scrollWidth>el.clientWidth+2).map(el=>el.tagName)};
    });
    assert.equal(m.width,w);
    assert.deepEqual(m.clipped,[],tag+" "+w);
    assert.ok(m.colored>20);
    if(process.env.SHOTS&&[1440,390].includes(w))
      await tab.screenshot({fullPage:true,path:path.join(process.env.SHOTS,"anon-"+tag+"-"+w+".png")});
  }
  for(const width of [1440,1200,1024,960,820,795,760,515,420,390,360,320]){
    await tab.setViewportSize({width,height:900});
    assert.deepEqual(await locate("U1.DL101"),["ANON_72407",1]);
    await inspect(width,"term");
    const original=await tab.evaluate(()=>paper.toDataURL());
    await tab.click("#ghost");
    assert.notEqual(await tab.evaluate(()=>paper.toDataURL()),original);
    await tab.click("#ghost");
    await tab.click("#whole");
    assert.notEqual(await tab.evaluate(()=>paper.toDataURL()),original);
    await tab.click("#zoomIn");await tab.click("#zoomOut");await tab.click("#fit");
    assert.equal(await tab.evaluate(()=>paper.toDataURL()),original);
    for(const key of ["P232291","v1311552","W1925649","anon_72407"])
      assert.deepEqual(await locate(key),["ANON_72407",1]);
    assert.deepEqual(await locate("A1328295"),["A1328295",1]);
    assert.match(await tab.textContent("#record"),/32\.214804/);
    await inspect(width,"slot");
    await tab.click("summary");
    assert.match(await tab.innerText("#record"),/复测/);
    await tab.click("#zones");
    await tab.selectOption("#filter","44");
    assert.equal(await tab.evaluate(()=>items.length),3);
    await tab.click("#next");await tab.click("#prev");
    await tab.click("#pins");
    await tab.selectOption("#filter","PVW");
    assert.equal(await tab.evaluate(()=>items.length),28);
    await tab.selectOption("#legendFilter","explicit");
    assert.ok(await tab.isVisible("#empty"));
    await tab.click("#wipe");
    assert.equal(await tab.evaluate(()=>items.length),655);
    await locate("U1.UNKNOWN9");
    assert.equal(await tab.isVisible("#result"),false);
    widths.push(width);
  }
  assert.deepEqual(errors,[]);assert.deepEqual(external,[]);
  console.log(JSON.stringify({browser:browser.version(),...observed,widths,errors,external},null,2));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
