"use strict";
const $=id=>document.getElementById(id);
const {index:board,shapes,cases}=JSON.parse($("objects").textContent);
const terminals=board.terminals,regions=board.regions;
const paper=$("board"),map=$("map"),layer=$("filter"),symbol=$("legendFilter");
const records=new Map();
const label={legend:"有功能文字",explicit:"明确限制",number:"只有编号",symbol:"仅定位符号",placeholder:"临时代号"};
const form={P:"仅焊盘",PV:"盘与孔",PW:"盘与线",PVW:"盘、孔和线"};
const styles={pad:"#e4b264",track:"#65dab8",via:"#6db5fa",void:"#0a1d22"};
const esc=v=>String(v).replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
const mm=x=>Number((x/1e6).toFixed(6));
const pos=p=>p.map(mm).join(" , ");
const line=(key,value)=>`<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`;
const full=[0,0,370e6,265e6];
let group="pins",items=[],cursor=0,chosen="",rect,viewport=null,drag=null;
for(const [name,t]of Object.entries(terminals)){
  for(const key of [name,t.terminal,...Object.keys(t.objects)])records.set(key,[name]);
}
for(const [name,r]of Object.entries(regions)){
  records.set(name,[name]);
  if(!records.has(r.wire))records.set(r.wire,[]);
  records.get(r.wire).push(name);
}
if(records.size!==board.summary.index_keys||board.release!=="BLOCKED"||board.signoff!==false)
  throw Error("unverified anonymous scope");
$("hash").textContent=board.source;
function bounds(k){
  if(regions[k])return regions[k].box;
  const t=terminals[k],s=shapes[k],xs=[],ys=[];
  const add=([x,y],r=0)=>{xs.push(x-r,x+r);ys.push(y-r,y+r)};
  if(s.pad.dia)add(t.point,s.pad.dia/2);
  else for(const [dx,dy]of s.pad.polygon)add([t.point[0]+dx,t.point[1]+dy]);
  for(const side of t.segments){add(side.a,side.width_nm/2);add(side.b,side.width_nm/2)}
  if(t.via)add(t.via.xy,s.ring.dia/2);
  return [Math.min(...xs),Math.min(...ys),Math.max(...xs),Math.max(...ys)];
}
function frame(b){return {x:(b[0]+b[2])/2,y:(b[1]+b[3])/2,w:b[2]-b[0],h:b[3]-b[1],zoom:1}}
function polygon(ctx,pts,dx=0,dy=0){
  ctx.moveTo(pts[0][0]+dx,pts[0][1]+dy);
  for(let i=1;i<pts.length;i++)ctx.lineTo(pts[i][0]+dx,pts[i][1]+dy);
  ctx.closePath();
}
function dot(ctx,[x,y],d,style){
  ctx.beginPath();ctx.arc(x,y,d/2,0,2*Math.PI);ctx.fillStyle=style;ctx.fill();
}
function art(g){
  if(regions[chosen]){
    const r=regions[chosen];
    g.beginPath();
    for(const ring of r.rings)polygon(g,ring);
    g.fillStyle=styles.pad;
    g.fill("evenodd");
    return;
  }
  const t=terminals[chosen],s=shapes[chosen];
  if(s.pad.dia)dot(g,t.point,s.pad.dia,styles.pad);
  else{g.beginPath();polygon(g,s.pad.polygon,...t.point);g.fillStyle=styles.pad;g.fill()}
  for(const w of t.segments){
    g.beginPath();g.moveTo(...w.a);g.lineTo(...w.b);g.lineCap="round";
    g.lineWidth=w.width_nm;g.strokeStyle=styles.track;g.stroke();
  }
  if(t.via){
    dot(g,t.via.xy,s.ring.dia,styles.via);
    dot(g,t.via.xy,t.via.source_drill_nm,styles.void);
  }
}
function units(x){
  const unit=10**Math.floor(Math.log10(x));
  return unit*(x/unit>=5?5:x/unit>=2?2:1);
}
function camera(canvas,window,margin=35){
  const dpr=window.device||Math.min(3,devicePixelRatio||1);
  const w=canvas.clientWidth,h=canvas.clientHeight;
  if(w<1||h<1)return null;
  canvas.width=Math.round(w*dpr);canvas.height=Math.round(h*dpr);
  const s=Math.min((w-margin*2)/Math.max(1000,window.w),(h-margin*2)/Math.max(1000,window.h))*window.zoom;
  const g=canvas.getContext("2d");
  g.setTransform(dpr,0,0,dpr,0,0);
  g.fillStyle="#10282e";g.fillRect(0,0,w,h);
  return {w,h,g,s,px:x=>w/2+(x-window.x)*s,py:y=>h/2-(y-window.y)*s};
}
function draw(){
  if(!chosen)return;
  const c=camera(paper,viewport,46);
  if(!c)return;
  const {w,h,g,s,px,py}=c;
  viewport.scale=s;
  const tick=units(86/s);
  g.lineWidth=1;
  g.strokeStyle="#213f45";
  g.beginPath();
  for(let x=px(0)%(tick*s);x<=w;x+=tick*s){g.moveTo(x,0);g.lineTo(x,h)}
  for(let y=py(0)%(tick*s);y<=h;y+=tick*s){g.moveTo(0,y);g.lineTo(w,y)}
  g.stroke();
  g.save();
  g.translate(w/2,h/2);g.scale(s,-s);g.translate(-viewport.x,-viewport.y);
  g.strokeStyle="#86aba5";g.lineWidth=1/s;
  g.beginPath();g.roundRect(0,0,370e6,265e6,2e6);g.stroke();
  if($("ghost").getAttribute("aria-pressed")==="true")g.globalAlpha=.58;
  art(g);
  g.restore();
  const center=frame(rect);
  if(Math.max(center.w*s,center.h*s)<20){
    g.beginPath();g.lineWidth=1.5;g.strokeStyle="#ffda84";
    g.arc(px(center.x),py(center.y),12,0,2*Math.PI);g.stroke();
  }
  const scale=units(Math.min(144,w*.37)/s);
  g.fillStyle="#0b2027";g.fillRect(11,h-46,Math.max(100,scale*s+23),40);
  g.fillStyle="#e2efec";g.font="12px monospace";
  g.fillText((scale<1e6?Math.round(scale/1000*100)/100+" µm":mm(scale)+" mm"),20,h-26);
  g.strokeStyle="#cce4dd";g.lineWidth=1.5;
  g.beginPath();g.moveTo(20,h-20);g.lineTo(20,h-14);g.lineTo(20+scale*s,h-14);g.lineTo(20+scale*s,h-20);g.stroke();
  g.textAlign="right";
  const text=regions[chosen]?.wire||terminals[chosen]?.terminal;
  const width=g.measureText(text).width+15;
  g.fillStyle="#0b2027";g.fillRect(w-width-11,11,width,25);
  g.fillStyle="#def4f2";g.fillText(text,w-18,28);
  const overview=camera(map,frame(full),4);
  if(overview){
    const m=overview.g;
    m.strokeStyle="#80a9a6";m.strokeRect(overview.px(0),overview.py(265e6),370e6*overview.s,265e6*overview.s);
    dot(m,[overview.px(center.x),overview.py(center.y)],7,"#ffc765");
  }
}
function zoom(factor,x=paper.clientWidth/2,y=paper.clientHeight/2){
  if(!chosen||!viewport.scale)return;
  const old=viewport.zoom;
  viewport.zoom=Math.max(.35,Math.min(65,old*factor));
  const delta=(1-old/viewport.zoom)/viewport.scale;
  viewport.x+=(x-paper.clientWidth/2)*delta;
  viewport.y-=(y-paper.clientHeight/2)*delta;
  draw();
}

function pinCard(k){
  const t=terminals[k],s=shapes[k],v=t.via,sym=t.symbol;
  const xy=sym.point?`PDF 第 ${sym.page} 页　${sym.point.join(", ")} pt`:"查无对应页";
  const info=[["匿名网",k],["来源",xy],["PinMap","第 "+t.pinmap_page+" 页 · 单元 "+t.unit],
              ["脚位 / mm",pos(t.point)],["焊盘",t.pad+" · "+(s.pad.dia?"直径 "+mm(s.pad.dia)+" mm":s.pad.polygon.length+" 个顶点")]];
  if(v){
    info.push(["过孔",v.key+" · L"+t.objects[v.key].join("–")],
        ["孔心 / mm",pos(v.xy)],["孔径 / 盘径",mm(v.source_drill_nm)+" / "+mm(s.ring.dia)+" mm"]);
    if(s.ring.omitted.length)info.push(["去环层",s.ring.omitted.join("、")]);
  }
  for(const seg of t.segments)
    info.push(["走线 #"+seg.id,seg.chain+" · L"+seg.layer+" · "+mm(seg.width_nm)+" mm"]);
  const ties=t.edges.map(([a,b,z])=>`<p><code>${esc(a)} ↔ ${esc(b)}　L${z}</code></p>`).join("");
  return `<small>${form[t.form]}　·　${label[sym.type]}</small>
    <h2>${esc(t.terminal)}</h2><p class="caption">原图标注　${esc(sym.text??"未读到可判定文字")}</p>
    <dl>${info.map(pair=>line(...pair)).join("")}</dl>
    <h3>同网接触　${t.edges.length} 处</h3><div id="edges">${ties||"仅有焊盘，记录内未见同网引出。"}</div>
    <p class="notice">保留 ERC 警告。${sym.type==="explicit"?"核对器件资料中对应的限制，禁止自行连接。":"请核对对应器件的引脚约束，未知功能不得自动标成 NC。"}</p>`;
}

function copperCard(k){
  const r=regions[k];
  const data=[["所属网络",r.wire],["同网独立区",records.get(r.wire).length+" 个"],
    ["左下 / mm",pos(r.box.slice(0,2))],["右上 / mm",pos(r.box.slice(2,4))],
    ["原始铜面积",r.original_mm2+" mm²"],["R12 铜面积",r.copper_mm2+" mm²"],
    ["原图 / R12 内窗",r.source_windows+" / "+(r.rings.length-1)],
    ["弦高上限",r.sagitta_nm+" nm"]];
  if(r.slot)data.push(["槽口退让",r.trim_mm2+" mm²"]);
  return `<small>L${r.layer}　·　无端子铜区</small>
    <h2>${k}</h2><p class="caption">R12 对象　${r.id}</p>
    <dl>${data.map(pair=>line(...pair)).join("")}</dl>
    <h3>核对轮廓</h3><p class="caption">${r.slot?"本区有一处铣槽退让。":""}原始面积按解析圆弧计，R12 使用折线。内窗已扣除。</p>
    <p class="notice">找不到端子不能证明铜区无用。先查来源和邻层功能，保留原始边界。</p>`;
}

function guidance(t){
  const key=!t?"C095":t.form!=="P"?"C096":t.symbol.type!=="legend"?"C094":"C044";
  const item=cases[key];
  const check={wrong:"错误",right:"正确",cause:"原因",repair:"修复",test:"复测",limit:"边界"};
  const body=Object.entries(check).map(([k,v])=>"<p><strong>"+v+"</strong>"+esc(item[k])+"</p>").join("");
  return '<details><summary>'+key+' · 查看正误、修复与复测</summary>'+body+'</details>';
}
function pick(i){
  cursor=i;chosen=items[i]||"";
  const t=terminals[chosen],r=regions[chosen];
  $("count").textContent=(chosen?i+1:0)+" / "+items.length;
  $("prev").disabled=!i;
  $("next").disabled=i>=items.length-1;
  $("empty").hidden=!!chosen;
  $("result").hidden=!chosen;
  if(!chosen){$("record").replaceChildren();return}
  $("coord").textContent="L"+(t?t.side:r.layer)+"　·　"+chosen;
  $("record").innerHTML=(t?pinCard(chosen):copperCard(chosen))+guidance(t);
  $("ghost").hidden=!t||t.form==="P";
  $("ghost").setAttribute("aria-pressed","false");
  const keys=t?[["pad","焊盘"],...(t.segments.length?[["track","导线"]]:[]),
        ...(t.via?[["via","过孔盘"],["void","孔内"]]:[])]:[["pad","R12 铜面"],["void","无铜区"]];
  $("legend").innerHTML=keys.map(([type,name])=>`<span><i style="background:${styles[type]}"></i>${name}</span>`).join("")+
        "<small>仅显示本层投影</small>";
  rect=bounds(chosen);viewport=frame(rect);draw();
}
function applyFilters(prefer){
  const pins=group==="pins";
  items=Object.keys(pins?terminals:regions).filter(k=>{
    const t=terminals[k];
    return pins?(!layer.value||t.form===layer.value)&&(!symbol.value||t.symbol.type===symbol.value):
        (!layer.value||regions[k].layer===Number(layer.value))&&(!symbol.value||symbol.value===regions[k].wire);
  });
  $("query").value="";
  pick(Math.max(0,items.indexOf(prefer)));
}
function options(next){
  group=next;
  const pins=group==="pins";
  $("pins").setAttribute("aria-pressed",String(pins));
  $("zones").setAttribute("aria-pressed",String(!pins));
  layer.replaceChildren(new Option(pins?"全部连接":"全部铜层",""));
  symbol.replaceChildren(new Option(pins?"全部标注":"全部匿名网",""));
  symbol.setAttribute("aria-label",pins?"原图标注":"无端子网络");
  if(pins){
    for(const [k,v]of Object.entries(form))layer.add(new Option(v+" · "+board.summary.forms[k],k));
    for(const [k,v]of Object.entries(label))symbol.add(new Option(v,k));
  }else{
    for(const [k,n]of Object.entries(board.summary.region_by_layer))layer.add(new Option("L"+k+" · "+n,k));
    for(const k of [...new Set(Object.values(regions).map(x=>x.wire))].sort())symbol.add(new Option(k,k));
  }
}
function search(){
  const q=$("query").value.trim().toUpperCase();
  if(!q){applyFilters();return}
  const matches=records.get(q);
  if(matches){options(terminals[matches[0]]?"pins":"zones");items=matches}
  else items=[];
  pick(0);
}
$("find").onsubmit=e=>{e.preventDefault();search()};
$("query").addEventListener("search",()=>{if(!$("query").value)applyFilters()});
$("wipe").onclick=()=>{options(group);applyFilters()};
$("pins").onclick=()=>{options("pins");applyFilters("ANON_72407")};
$("zones").onclick=()=>{options("zones");applyFilters("A1328295")};
layer.onchange=symbol.onchange=()=>applyFilters();
$("prev").onclick=()=>pick(cursor-1);
$("next").onclick=()=>pick(cursor+1);
$("ghost").onclick=()=>{
  $("ghost").setAttribute("aria-pressed",String($("ghost").getAttribute("aria-pressed")!=="true"));draw();
};
$("fit").onclick=()=>{viewport=frame(rect);draw()};
$("whole").onclick=()=>{viewport=frame(full);draw()};
$("zoomIn").onclick=()=>zoom(1.4);
$("zoomOut").onclick=()=>zoom(1/1.4);
document.addEventListener("keydown",e=>{
  if(e.target.matches("input, select")||e.ctrlKey||e.altKey||e.metaKey)return;
  if(e.key==="ArrowRight")$("next").click();
  if(e.key==="ArrowLeft")$("prev").click();
  if(e.key==="+"||e.key==="=")zoom(1.4);
  if(e.key==="-")zoom(1/1.4);
});
paper.addEventListener("wheel",e=>{
  e.preventDefault();zoom(Math.exp(-.001*e.deltaY),e.offsetX,e.offsetY);
},{passive:false});
paper.onpointerdown=e=>{
  if(!chosen||!e.isPrimary)return;
  paper.setPointerCapture(e.pointerId);
  drag={x:e.clientX,y:e.clientY,start:{...viewport}};
};
paper.onpointermove=e=>{
  if(!drag||!e.isPrimary)return;
  viewport.x=drag.start.x-(e.clientX-drag.x)/viewport.scale;
  viewport.y=drag.start.y+(e.clientY-drag.y)/viewport.scale;
  draw();
};
paper.onlostpointercapture=paper.onpointerup=paper.onpointercancel=()=>{drag=null};
new ResizeObserver(draw).observe(paper);
options("pins");
applyFilters("ANON_72407");
if(location.hash.length>1){$("query").value=location.hash.slice(1);search()}
