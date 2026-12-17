// Validate the unpacked private entry in a headless Chromium without network access.
const assert=require("node:assert/strict");
const fs=require("node:fs");
const path=require("node:path");
const {pathToFileURL,fileURLToPath}=require("node:url");
const {chromium}=require("playwright");
const root=path.resolve(process.argv[2]);
const files=Object.keys(require("../evidence/kit.json")).concat("SHA256SUMS").sort();
(async()=>{
 const browser=await chromium.launch({headless:true,executablePath:process.env.CHROME||undefined});
 try{
  const tab=await browser.newPage({offline:true});
  const errors=[],requests=[];
  tab.on("pageerror",err=>errors.push(err.message));
  tab.on("console",event=>{if(event.type()==="error")errors.push(event.text())});
  tab.on("request",req=>{if(!req.url().startsWith("file:"))requests.push(req.url())});
  await tab.goto(pathToFileURL(path.join(root,"Start.html")).href);
  const states=[];
  for(const width of [1440,1100,1024,820,768,760,420,390,320]){
   await tab.setViewportSize({width,height:900});
   const result=await tab.evaluate(()=>({
     title:document.title,width:document.documentElement.scrollWidth,
     tucked:[...document.querySelectorAll("a,h1,h2,h3,p,dd,code,dt,span")]
       .filter(e=>e.clientWidth>0&&e.scrollWidth>e.clientWidth+1).map(e=>e.tagName),
     rendered:document.querySelector("img").naturalWidth,
     resources:[...new Set([...document.querySelectorAll("img,a")].map(el=>el.src||el.href))]
   }));
   assert.equal(result.width,width);
   assert.deepEqual(result.tucked,[]);
   assert.equal(result.rendered,1820);
   assert.deepEqual(result.resources.map(u=>path.relative(root,fileURLToPath(u)).split(path.sep).join("/")).sort(),files);
   for(const url of result.resources)assert.ok(fs.statSync(fileURLToPath(url)).isFile());
   states.push(width);
   if(process.env.SHOTS&&[1440,390,768].includes(width)){
    await tab.screenshot({fullPage:true,path:path.join(process.env.SHOTS,"Start-"+width+".png")});
   }
  }
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  console.log(JSON.stringify({browser:browser.version(),states,files:files.length,errors,requests},null,2));
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
