const fs=require('node:fs');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
(async()=>{
 const [file,dest]=process.argv.slice(2);
 const base=pathToFileURL(path.dirname(path.resolve(file))).href+'/';
 const b=await chromium.launch({headless:true,executablePath:process.env.CHROME||undefined});
 try{
  const p=await b.newPage();
  const bad=[];
  p.on('pageerror',e=>bad.push(e.message));
  await p.route('**/*',r=>r.request().url().startsWith(base)?r.continue():r.abort());
  await p.emulateMedia({media:'print'});
  await p.goto(pathToFileURL(path.resolve(file)).href);
  const result=await p.evaluate(async()=>{
   await document.fonts.ready;
   await Promise.all(Array.from(document.images,i=>i.decode()));
   const shapes=Array.from(document.querySelectorAll('section'),s=>{
    const foot=s.querySelector('footer')||s.querySelector('.stamp');
    const body=s.querySelector('main')||s.querySelector('.triplet');
    const overflow=Array.from(s.querySelectorAll('img,td,th,article,figcaption,h3,p,.duo,.digest')).filter(x=>x.scrollWidth>x.clientWidth+1);
    return [Math.round(foot.getBoundingClientRect().top-body.getBoundingClientRect().bottom),overflow.length];
   });
   return {pages:shapes.length,images:document.images.length,shapes};
  });
  console.log(JSON.stringify(result));
  assert.deepEqual(bad,[]);
  assert.equal(result.pages,38);assert.equal(result.images,71);
  assert(result.shapes.every(([gap,wide])=>gap>5 && !wide),'content overlaps a footer or overflows');
  const pdf=await p.pdf({printBackground:true,preferCSSPageSize:true,tagged:true,outline:true,timeout:120000});
  fs.writeFileSync(dest,pdf,{flag:'wx',mode:0o600});
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
