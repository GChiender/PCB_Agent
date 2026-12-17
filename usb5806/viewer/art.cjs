const {chromium}=require('playwright');
const {pathToFileURL}=require('url'),fs=require('fs'),path=require('path');
(async()=>{
const b=await chromium.launch({executablePath:process.env.HUB_CHROMIUM || undefined,headless:true,args:['--disable-gpu']})
try{
 const p=await b.newPage({viewport:{width:1450,height:1000},deviceScaleFactor:2.25});
 await p.goto(pathToFileURL(process.cwd()+'/index.html').href);
 await p.evaluate(()=>document.fonts.ready)
 await p.addStyleTag({content:'.stage{position:fixed;z-index:99;top:0;left:0;min-height:0!important;width:690px;height:725px}.tools,.corner{display:none}'})
 for(const [id,mode,sel,kind,zoom,x,y,w,h] of [
   ['board','routes',3,'RX',1,146,102,690,723],
   ['up','routes',0,'TX',4.2,130,58,610,560],
   ['pin83','routes',0,'TX',15,144,96,570,400],
   ['compare','gaps',0,'TX',14,141.9,108.65,600,436],
   ['back','layers',5,'TX',6.2,146,102,630,495],
   ['vcc','layers',3,'TX',1,146,102,635,666],
   ['gnd','layers',1,'TX',1,146,102,635,666],
   ['feed','routes',5,'D',3,191,102,560,652],
   ['p3','routes',3,'TX',3.4,115,148,630,536]
 ]){
   await p.evaluate(([id,mode,sel,kind,zoom,x,y,w,h])=>{
    Object.assign(board,{mode,kind,port:mode==='routes'?sel:0,layer:mode==='layers'?sel:0,zoom,x,y,pin:id==='pin83'?83:0});
    const stage=document.getElementById('stage');stage.style.width=w+'px';stage.style.height=h+'px';render()
   },[id,mode,sel,kind,zoom,x,y,w,h]);
   await p.locator('#stage').screenshot({path:'viewer/'+id+'.png'});
 }
}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
