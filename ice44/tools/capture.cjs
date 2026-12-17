// Render our own offline canvases for a private engineering review. No external requests.
const {chromium} = require('playwright');
const fs = require('node:fs');
const assert = require('node:assert/strict');
const path = require('node:path');
const {createHash}=require('node:crypto');
const {pathToFileURL} = require('node:url');
const [r2,r6,dest,r12]=process.argv.slice(2);
const sha=data=>createHash('sha256').update(data).digest('hex');
const pins={R2:require('../evidence/native.json').board_sha256,R6:require('../evidence/model6.json').source};
pins.R12=require("../evidence/model12.json").source;
const ledger={boards:pins,pictures:{}};
async function capture(b,file,tag){
 const p=await b.newPage({viewport:{width:1440,height:920},deviceScaleFactor:1.75});
 const url=pathToFileURL(path.resolve(file)).href;
 const errors=[];
 p.on('pageerror',e=>errors.push(e.message));
 await p.route('**/*',r=>r.request().url()===url?r.continue():r.abort());
 await p.goto(url);
 await p.waitForFunction(m=>document.documentElement.dataset.ready===m,tag);
 assert.equal(await p.evaluate(()=>D.hash),pins[tag]);
 await p.addStyleTag({content:'#board{position:fixed!important;left:0!important;top:0!important;width:1040px!important;height:760px!important}'});
 await p.evaluate(()=>{resize();home()});
 const snap=async(name,i,focus)=>{
  await p.evaluate(([layer,focus])=>{
   mode='draw';component='';finding=null;home();
   C.dataset.printLabels=focus?'yes':'';
   changeLayer(layer);
   $('ids').checked=layer===0;
   if(focus?.startsWith('e99')){
    reinforce=focus==='e99On';terminalAt('U1.E99');
   }else if(focus?.startsWith('via')){
    layerProfiles=focus==='viaLayer';viaAt(D.nonfunctional[0],5);
   }else if(focus?.startsWith('compare')){
    const pci=D.margins[1],prior=focus==='compare7';
    reviewAt({...pci,prior,xy:prior?pci.pcie.priorHint:pci.pcie.currentHint});
   }else if(focus==='mdc9'||focus==='mdc10'){
    mdcAt(focus==='mdc9',27);
   }else if(focus==='fragment'){
    fragmentAt(0);
   }else if(focus==='feed1'||focus==='feed2'){
    feedAt(focus==='feed1'?'L134.2':'PR611.1');
   }else if(focus==='bdFront' || focus==='bdRear'){
    recessAt(0,focus==='bdRear');
   }else if(focus==='bdNearest' || focus==='bdKeep'){
    viaAt('V271716',focus==='bdKeep'?5:12);
   }else if(focus==='terminal'){
    terminalAt('U1.EG113');
   }else if(focus==='clock'){
    terminalAt('U25.3');
   }else if(focus==='pair'){
    mode='both';select('TSC00_TD0',false);z=5;fit(bounds(selected));
   }else if(focus==='return'){
    const r=D.pairs.find(p=>p.check).check[0];
    reviewAt({net:r[0],layer:r[1],label:r[2],xy:r.slice(3)});
   }else if(focus==='edge')reviewAt(D.reviews.find(r=>r.label==='ME103'));
   else if(focus==='mask')reviewAt(D.reviews.find(r=>r.object && r.label==='J1.GH2'));
   else if(focus==='gap')reviewAt(D.margins[0]);
   else if(focus==='pci')reviewAt(D.margins.at(-1));
   else {
    if(layer)finding={layer:-1};
    s=Math.min((w-32)/370,(h-40)/265);
    redraw();
   }
  },[i,focus]);
  if(tag!=='R2')await p.waitForFunction(()=>document.documentElement.dataset.painted===String(z||1)&&cache.has(z||1));
  const img=await p.evaluate(async()=>{
   await new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)));
   draw();
   return [z,C.width,C.height,C.toDataURL('image/png').split(',')[1]];
  });
  assert(img[1]>1600 && img[2]>1000);
  if(!focus)assert.equal(img[0],i);
  const png=Buffer.from(img[3],'base64');
  assert(png.length>14000);
  fs.writeFileSync(path.join(dest,name+'.png'),png,{flag:'wx'});
  ledger.pictures[name]={layer:img[0],width:img[1],height:img[2],sha:sha(png)};
 };
 await snap(tag,0);
 if(tag==='R12'){
  for(let i=1;i<=44;i++){
   await snap('L'+String(i).padStart(2,'0'),i);
   if(i%5===0)console.log(i);
  }
 }
 if(tag==='R12'){
  for(const key of ['e99Off','e99On','viaStandard','viaLayer','terminal','clock','compare7','compare8','mdc9','mdc10','fragment','feed1','feed2','bdFront','bdRear','bdNearest','bdKeep'])await snap(key,0,key);
  for(const [a,b]of [['e99Off','e99On'],['viaStandard','viaLayer'],['compare7','compare8'],['mdc9','mdc10'],['feed1','feed2'],['bdFront','bdRear'],['bdNearest','bdKeep']])assert.notEqual(ledger.pictures[a].sha,ledger.pictures[b].sha);
 }
 if(tag==='R6'){
  for(const special of ['pair','return','mask','edge','gap','pci'])await snap(special,0,special);
 }
 await p.close();
 assert.deepEqual(errors,[]);
}
(async()=>{
 fs.mkdirSync(dest,{mode:0o700});
 const b=await chromium.launch({headless:true,executablePath:process.env.CHROME||undefined});
 try{
  await capture(b,r2,'R2');
  await capture(b,r6,'R6');
  await capture(b,r12,'R12');
  assert.equal(Object.keys(ledger.pictures).length,70);
  fs.writeFileSync(path.join(dest,'frames.json'),JSON.stringify(ledger,null,2)+'\n',{flag:'wx'});
 }finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
