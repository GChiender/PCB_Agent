const {chromium}=require('playwright');
const {pathToFileURL}=require('url'),fs=require('fs'),path=require('path');
(async()=>{
const b=await chromium.launch({executablePath:process.env.HUB_CHROMIUM || undefined,headless:true,args:['--disable-gpu']})
try{
const p=await b.newPage({viewport:{width:1000,height:1200}});
await p.emulateMedia({media:'print'})
await p.goto(pathToFileURL(process.cwd()+'/研读手册.html').href)
await p.evaluate(()=>document.fonts.ready)
let data=await p.evaluate(()=>{
 const all=s=>Array.from(document.querySelectorAll(s))
 return {gaps:all('article').map(a=>Math.floor(a.querySelector('footer').getBoundingClientRect().top-a.querySelector('main').getBoundingClientRect().bottom)),over:all('td,th,div,li,figure,article,p').filter(el=>el.scrollWidth>el.clientWidth+1).map(el=>el.textContent.trim().slice(0,48)),broken:all('img').filter(i=>i.naturalWidth===0).map(i=>i.src),anchors:all('a').filter(a=>a.getAttribute('href').startsWith('#')&&!document.querySelector(a.getAttribute('href'))).length,links:all('a').length};
})
console.log(data);if(data.gaps.length!==20||Math.min(...data.gaps)<14||data.over.length||data.broken.length||data.anchors)throw Error("invalid pagination or links");
await p.pdf({path:'USB5806-研读手册.pdf',preferCSSPageSize:true,printBackground:true,tagged:true,outline:true})
fs.writeFileSync('checks/manual.json',JSON.stringify(data,null,2)+'\n')
}finally{await b.close()}
})().catch(e=>{console.error(e);process.exitCode=1})
