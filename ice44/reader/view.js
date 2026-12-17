'use strict';
const $ = id => document.getElementById(id);
const C = $('board'), g = C.getContext('2d');
const root = document.documentElement;
const ink = name => getComputedStyle(root).getPropertyValue('--'+name).trim();
const colors = Object.fromEntries(['tx','rx','old','gold','accent','sub'].map(k=>[k,ink(k)]));
const pairNames = new Map(), groups = new Map(), conductors = new Map();
const show = (id,v) => { $(id).hidden = !v; };
const num = n => n.toLocaleString('en-US'), L = z => 'L'+String(z).padStart(2,'0');
const element = (tag,cls,text) => {
  const e=document.createElement(tag);
  if(cls)e.className=cls;
  if(text!==undefined)e.textContent=text;
  return e;
};
let D,study,selected,component='',z=0,mode='draw';
let w=1,h=1,device=1,s=1,base=1,cx=185,cy=132.5,frame=0;
const index = new Map(), points = new Map(), extras = new Map();
const cache = new Map();
const map = (x,y)=>[w/2+(x-cx)*s,h/2-(y-cy)*s];
const world = (x,y)=>[cx+(x-w/2)/s,cy-(y-h/2)/s];
const grab = new Map();
let drag, moved=false, hover=null;
const matchLayer = (p,layer) => !layer || p.z===layer || (!study && layer===1);
const kind = (layer,i) => {
  if(groups.has(i))return groups.get(i)[0].dir.toLowerCase();
  if(/VCC|PWR|POWER/.test(layer.name) || layer.kind==='power')return 'supply';
  if(/GND/.test(layer.name))return 'gnd';
  return 'ctrl';
};

const viaIndex=new Map(),reversePins=new Map();
let layerProfiles=true;
function addVias(){
  if(!D.drillInfo)return;
  if(D.drillInfo.length!==D.barrels.length)throw Error('via data incomplete');
  D.drillInfo.forEach(([label],i)=>viaIndex.set(label,i));
  for(const pair of D.pairs)for(const sig of [pair.p,pair.n]){
    for(const key of sig.launch.slice(0,2))reversePins.set(key,pair.id);
  }
  $('search').placeholder='查网络、引脚、位号或孔号';
}
function holeButton(key,label=key){
  const b=element('button','holeJump',label);
  b.title=key+' · '+D.drillInfo[viaIndex.get(key)][1];
  b.onclick=()=>viaAt(key);
  return b;
}
function viaAt(key,layer){
  const i=viaIndex.get(key);
  const [x,y,start,end,d,size]=D.barrels[i];
  const [,net,,absent]=D.drillInfo[i];
  const match=reversePins.get(key);
  const side=match?pairNames.get(match):selected;
  const target=layer || absent[0] || (start<=side.z&&side.z<=end?side.z:start);
  $('vias').checked=true;
  reviewAt({kind:'barrel',label:key,layer:target,xy:[x,y],i});
}
function drillDetails(el,r,row){
  const [x,y,start,end,d,size]=D.barrels[r.i];
  const [label,net,code,absent]=D.drillInfo[r.i];
  const inside=start<=z && z<=end;
  const own=reversePins.get(label);
  row('网络',net);
  row('孔跨层',L(start)+' – '+L(end));
  row('孔径 / 盘径',d.toFixed(4)+' / '+size.toFixed(4)+' mm');
  row('当前层',!inside?'跨度之外':layerProfiles&&absent.includes(z)?'无独立铜环':layerProfiles?'有独立铜环':'统一盘径');
  el.append(element('p','footprint',code));
  if(D.power)capBack(el,label);
  if(absent.length){
    const physical=D.nativeMasks?'原生逐层孔盘 · R12':'原始分层孔盘 · 对照';
    const note=element('p','muted',physical+'。以下层没有独立铜环。选择层号可查看孔壁。');
    const levels=element('div','missingRings');
    for(const n of absent){
      const jump=element('button','',L(n));
      jump.id='ring'+n;
      jump.setAttribute('aria-pressed',layerProfiles&&n===z);
      jump.title='在 '+L(n)+' 查看 '+label+' 的分层孔盘';
      jump.onclick=()=>{layerProfiles=true;changeLayer(n)};
      levels.append(jump);
    }
    el.append(note,levels);
  }
  const block=element('div','drillActions');
  const toggle=element('button','',layerProfiles?'切到统一盘径':'切到逐层孔盘');
  toggle.id='profileToggle';
  toggle.onclick=()=>{layerProfiles=!layerProfiles;status();redraw()};
  block.append(toggle);
  const back=element('button','',own?'回到信号对':'返回差分对');
  back.id='backToPair';
  back.onclick=()=>select(own||selected.id);
  block.append(back);
  el.append(block);
  recessData(el,r,row);
  if(D.projection[label]){
    el.append(element('p','muted','下列孔与当前孔的投影相交，钻孔跨度分离。点孔号对照。'));
    for(const key of D.projection[label])el.append(holeButton(key));
  }
  $('fitPair').textContent='重定位';$('focusLayer').textContent='退出孔位';
}
function pairHoles(el,pair){
  const section=element('details','launch');
  const cap=element('summary','','信号孔与邻近接地孔');
  section.append(cap);
  const grid=element('div','launchGrid');
  for(const sig of [pair.p,pair.n]){
    for(const [label,i] of [['芯片',0],['接口',1]]){
      grid.append(element('span','',sig.net.slice(-1)+' · '+label),holeButton(sig.launch[i]),holeButton(sig.launch[i+2],'地 '+sig.launch[i+2]));
    }
  }
  section.append(grid);
  el.append(section);
}

function indexData(){
  addVias();addTerminals();
  for(const p of D.pairs){
    pairNames.set(p.id,p);
    if(!groups.has(p.z))groups.set(p.z,[]);
    groups.get(p.z).push(p);
    const search=[p.id];
    for(const side of [p.p,p.n]){
      search.push(side.net);
      if(study)search.push(side.a,side.b);
      const shapes={};
      for(const k of ['path','old','fit','top','thin','wide'])if(side[k])shapes[k]=new Path2D(side[k]);
      conductors.set(side,shapes);
      const nums=side.path.slice(1).trim().split(/\s+/).map(Number);
      for(let i=0;i<nums.length;i+=2) {
        const key=Math.floor(nums[i]/8)*128+Math.floor(nums[i+1]/8);
        if(!points.has(key))points.set(key,new Set());
        points.get(key).add(p);
      }
    }
    for(const key of search)index.set(key,p.id);
  }
  for(const [key,item] of Object.entries(D.parts))extras.set(key,item);
  for(const [x,y,d,label] of D.holes)if(!extras.has(label))extras.set(label,[x,y,1,'ME',[x-d,y-d,x+d,y+d]]);
  const layerList=$('layers');
  D.layers.forEach((layer,i)=>{
    const key=i+1;
    const button=element('button',kind(layer,key),String(key).padStart(2,'0'));
    button.title=L(key)+' · '+layer.name;
    button.setAttribute('aria-label',button.title);
    button.dataset.layer=key;
    button.onclick=()=>changeLayer(key);
    layerList.append(button);
  });
}
function status(){
  markStation=null;
  $('coverage').textContent=num(z?(groups.get(z)?.length||0):D.pairs.length)+' 对';
  if(!study && z===1)$('coverage').textContent='1,024 对引出';
  const pin=finding?.kind==='terminal';
  $('lookupHeading').textContent=pin?'引脚与网络':finding?.kind==='barrel'?'过孔':component?'元件':'差分对';
  if(finding?.kind==='alarm'){ $('lookupHeading').textContent='编辑器复核';$('coverage').textContent=num(D.drc.total)+' 条'; }
  if(finding?.title){$('lookupHeading').textContent='版图复核';$('coverage').textContent=D.mode}
  if(pin)$('coverage').textContent=num(terminalGroups.size)+' 网';
  if(component)$('coverage').textContent=num(devicePins.get(component)?.length||0)+' 脚';
  if(component&&!D.terminals)$('coverage').textContent='';
  if(finding?.kind==='barrel')$('coverage').textContent=num(D.barrels.length)+' 孔';
  document.querySelector('.pairNav').hidden=Boolean(finding||component);
  $('layerName').textContent=z?L(z)+' / '+D.layers[z-1].name.replace(/^L\d+_/,''):'全部铜层';
  $('layerInfo').textContent=z?(study?num((D.layers[z-1].count||D.layers[z-1].cu.length))+' 铜区 · '+num(D.layers[z-1].voids)+' 开窗':
    (groups.has(z)?'练习走线':z===1?'逻辑接口边界':kind(D.layers[z-1],z)==='gnd'?'参考面示意':'保留层')) :
    (study?'26 + 18 · 高速走线总览':'44 层 · 逻辑接口总览');
  for(const button of $('layers').children)button.setAttribute('aria-pressed',Number(button.dataset.layer)===z);
  $('all').setAttribute('aria-pressed',z===0);
  for(const b of $('modes').children)b.setAttribute('aria-pressed',b.dataset.mode===mode);
  show('fitLabel',study && mode!=='old');
  show('oldLabel',mode==='both');
  const signs=component?'元件与固定位置':selected.id;
  $('active').textContent=component||signs;
  $('pairLayer').textContent=component?L(extras.get(component)[2]):selected.dir+' · '+L(selected.z);
  const el=$('details');
  el.replaceChildren();
  const row=(a,b,cls='')=>{
    const div=element('div','line '+cls);
    div.append(element('span','',a),element('code','',b));
    el.append(div);
  };
  if(finding && !finding.net){
    const r=finding;
    $('active').textContent=r.label;$('pairLayer').textContent=L(r.layer)+' · '+D.mode;
    row('位置 X / Y',r.xy.map(v=>v.toFixed(3)).join(' / ')+' mm');
    if(r.title)return exerciseDetails(el,r,row);
    if(r.kind==='alarm')return alarmControls(el,r,row);
    if(r.kind==='terminal')return terminalDetails(el,r,row);
    if(r.kind==='barrel')return drillDetails(el,r,row);
    if(r.kind){
      if(r.kind==='repair'){
        row('接地焊盘',r.mate);
        row('R5 净距',r.before.toFixed(6)+' mm');
        row('R6 净距',r.after.toFixed(6)+' mm');
        el.append(element('p','muted','橙色虚线显示 R5，金色显示 R6。练习按线中心到焊盘圆心距离减去半线宽与半径复算。'));
      }else{
        row('配对线',r.mate);
        row('初始弦近似',r.sample_mm.toFixed(6)+' mm');
        row('加密弦近似',r.fine_mm.toFixed(6)+' mm');
        if(r.arc)row('直线与圆弧',r.arc.toFixed(9)+' mm');
        if(r.pcie)pciNumbers(el,r,row);
        else el.append(element('p','muted','保留的 PCIe 线对。名义筛查值为 0.0762 mm。两种采样的净距均需复核。'));
      }
      $('fitPair').textContent='重定位';$('focusLayer').textContent='返回全层';
      return;
    }
    row('铜区编号',r.region);
    if(r.object){
      row('R4 重叠面积',r.before_overlap_mm2.toFixed(5)+' mm²');
      row('焊盘外形',r.land_mm.join(' × ')+' mm');
      row('R5 开窗',r.suggested_opening_mm.join(' × ')+' mm');
      row('R5 局部净距',r.after_gap_mm.toFixed(4)+' mm');
    }else{
      row('建议退让',r.after_edge_gap_mm.toFixed(3)+' mm');
      row('减铜面积',r.removed_mm2.toFixed(5)+' mm²');
    }
    el.append(element('p','muted','仅作模型对比。请结合层压、非功能焊盘和板厂工艺复查。'));
    $('fitPair').textContent='重定位';$('focusLayer').textContent='返回全层';
    return;
  }
  if(component){
    const [x,y,face,fp]=extras.get(component);
    row('坐标 X / Y',x.toFixed(3)+' / '+y.toFixed(3)+' mm');
    row('装配面',face===1?'顶面':'底面');
    const info=element('p','footprint',fp);
    el.append(info);
    const note=component==='ME103'||component==='ME104'?(['R5','R6','R7','R8','R9','R10','R11','R12'].includes(D.mode)?'原地环越界约 0.22 mm，练习版沿板框退让 0.25 mm，待机械复核。':'上下表面铜环超过名义板边约 0.22 mm，待查铣边资料。'):'显示位号的封装原点，方向按顶视图。';
    el.append(element('p','muted',note));
    contactLinks(el,devicePins.get(component),'本器件的引脚');
  }else{
    const p=selected;
    for(const [sig,r]of [['P',p.p],['N',p.n]]){
      const t=element('div','line terminal');
      const len=mode==='old'?r.source:r.length;
      t.append(element('span','letter '+sig.toLowerCase(),sig),element('span','',r.a+(p.dir==='TX'?' → ':' ← ')+r.b),element('code','',len.toFixed(3)+' mm'));
      el.append(t);
    }
    const vals=mode==='old'?'source':'length';
    row('对内平面长度差',Math.abs(p.p[vals]-p.n[vals]).toFixed(4)+' mm','metrics');
    if(study){
      row('ASIC 功能名',p.p.fn+' / '+p.n.fn);
      row('原理图页码',p.p.pages.join(' · '));
      if(p.sheet)row('KiCad 分图',p.p.b.split('.')[0]+' · 第 '+p.sheet+' 页');
      row('新画长度 P / N',p.p.new.toFixed(3)+' / '+p.n.new.toFixed(3)+' mm');
      row('信号孔跨度','L1 – L26');
      if(p.delta && mode!=="old")distancePlot(el,p);
      if(p.sheet)pairHoles(el,p);
      contactLinks(el,[p.p.a,p.p.b,p.n.a,p.n.b],'全板引脚图与同网端子');
      if(p.check)row('推定开窗待复核',p.check.length+' 处 · 见核验记录');
      if(mode==='both')row('原长 P / N',p.p.source.toFixed(3)+' / '+p.n.source.toFixed(3)+' mm');
    }else{
      row('信号孔跨度','L1 – L44');
      row('参考层',L(p.z-1)+' / '+L(p.z+1));
      row('中心距',mode==='old'?'0.25 mm':mode==='draw'?'0.35 mm':'0.25 → 0.35 mm');
      row('端点类型','练习逻辑边界');
    }
  }
  $('fitPair').textContent=component?'放大此处':'放大此对';
  $('focusLayer').textContent=z===(component?extras.get(component)[2]:selected.z)?'返回全层':'只看本层';
}

function fit(bounds){
  const [x,y,r,t]=bounds;
  cx=(x+r)/2;cy=(y+t)/2;
  const detail=D.recess?.[finding?.label]||finding?.title||finding?.pcie||finding?.kind==='alarm'||(D.patch&&finding?.label===D.patch.site);
  const pad=Math.max(detail ? .035 : 3,Math.max(r-x,t-y)*.10);
  s=Math.min((w-48)/(r-x+pad*2),(h-85)/(t-y+pad*2),base*(detail?850:75));
  s=Math.max(base,s);
  redraw();
}
function bounds(p){
  const x=[],y=[];
  for(const a of [p.p,p.n]){
    x.push(a.at[0],a.bt[0]); y.push(a.at[1],a.bt[1]);
    for(const k of ['path','old'])if(a[k]){
      const pts=a[k].slice(1).trim().split(/\s+/).map(Number);
      for(let i=0;i<pts.length;i+=2){x.push(pts[i]);y.push(pts[i+1]);}
    }
  }
  return [Math.min(...x),Math.min(...y),Math.max(...x),Math.max(...y)];
}
function home(){s=base;cx=185;cy=132.5;redraw();}
function zoom(f,x=w/2,y=h/2){
  const [u,v]=world(x,y);
  s=Math.max(base,Math.min(base*(finding?980:110),s*f));
  cx=u-(x-w/2)/s;cy=v+(y-h/2)/s;
  if(s===base)home();
  else redraw();
}
function resize(){
  const ratio=s/base;
  ({width:w,height:h}=C.getBoundingClientRect());
  if(!w||!h)return;
  device=Math.min(2.25,Math.max(1.25,window.devicePixelRatio||1));
  C.width=Math.round(w*device);C.height=Math.round(h*device);
  base=Math.min((w-(w<600?32:74))/370,(h-(h<414?95:106))/265);
  base=Math.max(.3,base);s=base*Math.max(1,ratio);
  redraw();
}
function changeLayer(n){
  if(n && finding?.kind==='web'){webAt(n,finding.foreign);return;}
  if(n && finding?.kind==='terminal'){
    z=n;finding.layer=z;hover=null;
    $('message').textContent=L(z)+' · '+finding.wire+' · 同网对象高亮';
    status();redraw();return;
  }
  if(n && finding?.kind==='barrel'){viaAt(finding.label,n);return;}
  finding=null;
  z=n;
  if(!component && groups.has(z) && selected.z!==z)selected=groups.get(z)[0];
  if(component && z && extras.get(component)[2]!==z)component='';
  hover=null;
  $('message').textContent=z&&!component&&!matchLayer(selected,z)?'当前层没有这对走线，可用“只看本层”切换到走线层。':'';
  status();home();
}
function select(id,focus=true){
  finding=null;
  component='';
  selected=pairNames.get(id);
  if(z && selected.z!==z)z=selected.z;
  $('message').textContent='';
  status();
  if(focus)fit(bounds(selected));else redraw();
}
function jump(key){
  const term=key.trim().toUpperCase();
  if((D.webs&&webQuery(term))||(D.fill&&cellQuery(term))||(D.power&&supplyQuery(term))){}
  else if(D.alerts && /^DRC-[1-9][0-9]*$/.test(term) && Number(term.slice(4))<=D.alerts.length)alertAt(Number(term.slice(4)));
  else if(D.expanded && /^BD-[1-9][0-9]*$/.test(term) && Number(term.slice(3))<=D.expanded.length)recessAt(Number(term.slice(3))-1);
  else if(D.dryPoints && /^DOT-[1-9][0-9]*$/.test(term) && Number(term.slice(4))<=D.dryPoints.length)fragmentAt(Number(term.slice(4))-1);
  else if(D.control && term===D.control.net)mdcAt(D.mode==="R9");
  else if(viaIndex.has(term))viaAt(term);
  else if(index.has(term))select(index.get(term));
  else if(D.terminals && Object.hasOwn(D.terminals,term))terminalAt(term);
  else if(terminalGroups.has(term))terminalAt(terminalGroups.get(term)[0]);
  else if(extras.has(term)){
    finding=null;component=term;z=extras.get(term)[2];$('message').textContent='';
    status();fit(extras.get(term)[4]);
  }else{
    $('message').textContent='没有找到。请核对网络全名、针脚或位号。';
    return;
  }
  $('search').value='';show('list',false);show('hover',false);
}
function cycle(delta){
  const list=groups.get(z)||D.pairs;
  const pos=list.indexOf(selected);
  select(list[(Math.max(0,pos)+delta+list.length)%list.length].id,s>base*1.2);
}


// R5 copper is delta-coded, signed little-endian nanometres, one gzip per layer.
const pending=new Set();
const padForms=new Map();
let finding=null;
async function unpackSheet(layer,i){
  if(pending.has(i))return;
  pending.add(i);
  try{
    const code=layer.stream;
    const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(code):Uint8Array.from(atob(code),q=>q.charCodeAt(0));
    const ds=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
    const raw=await new Response(ds).arrayBuffer();
    const src=new DataView(raw);
    let pos=0,n=0,openings=0;
    const read=()=>{const v=src.getInt32(pos,true);pos+=4;return v};
    const regions=[];
    while(pos<raw.byteLength){
      const type=read(),rings=read(),lens=[];
      if((type!==0&&type!==1)||rings<1||rings>layer.voids+1)throw Error('layer header');
      for(let r=0;r<rings;r++)lens.push(read());
      openings+=rings-1;
      let x=0,y=0;
      const path=new Path2D();
      for(const count of lens){
        if(count<3 || n+count>layer.points)throw Error('polygon count');
        for(let j=0;j<count;j++){
          x+=read();y+=read();
          if(j)path.lineTo(x/1e6,y/1e6);else path.moveTo(x/1e6,y/1e6);
        }
        path.closePath();n+=count;
      }
      regions.push([type,path]);
    }
    if(regions.length!==layer.count||openings!==layer.voids||n!==layer.points)throw Error('incomplete copper');
    const traces=(layer.wires||[]).map(([width,path])=>[width,new Path2D(path)]);
    if(cache.size>=4)cache.delete(cache.keys().next().value);
    cache.set(i,{regions,traces});
    if((z||1)===i)redraw();
  }catch(e){
    $('loading').textContent='本层解码失败，请重新核对文件。';show('loading',true);
    console.error(e);
  }finally{pending.delete(i)}
}
function obround(shape,color){
  const [x,y,p,q]=shape;
  g.beginPath();g.roundRect(x-p/2,y-q/2,p,q,p/2);g.fillStyle=color;g.fill();
}
function reviewAt(r){
  finding=r;
  if($('report').open)$('report').close();
  if(r.net)selected=pairNames.get(r.net.slice(0,-1));
  z=r.layer;
  const [x,y]=r.xy,d=r.suggested_opening_mm?.[1]||1;
  const side=r.title?(r.kind==='balance'?.945:r.kind==='feed'?1.45:.935):r.pcie ? .24 : r.label===D.patch?.site ? .94 : r.kind==='alarm'?1.05:(r.kind==='barrel' && D.recess?.[r.label]) ? .77 : Math.max(2,d);
  component='';hover=null;
  $('copper').checked=true;
  $('message').textContent=L(z)+' · '+r.label+' · '+(r.kind?
    (r.title?r.title:r.kind==='alarm'?'编辑器 · '+alertTitle[r.name]:r.kind==='terminal'?'全板引脚图 · '+r.wire:r.kind==='barrel'?'逐层孔盘复核':r.pcie?'第 7、8 版净距对比':r.kind==='repair'?'R5 与 R6 焊盘净距对比':'原有 PCIe 净距临界值待核') : r.net?'推定开窗与引出段的投影相交':
    (r.after_gap_mm?'修订后模型净距 '+r.after_gap_mm.toFixed(4)+' mm':'边缘退让 '+r.after_edge_gap_mm.toFixed(3)+' mm'));
  status();
  if(r.kind==="tile")fit([10*r.x,10*r.y,10*r.x+10,10*r.y+r.h]);
  else fit([x-side,y-side,x+side,y+side]);
}
function markReview(){
  if(!finding||finding.layer!==z)return;
  if(finding.kind==='barrel')markBore(finding);
  if(finding.kind==='terminal' && finding.label===D.patch?.site && z===1)markReinforcement();
  if(finding.title)return paintExercise(finding);
  if(finding.pcie)return measurePci(finding);
  const [x,y]=finding.xy;
  g.save();
  if(finding.kind==='repair'){
    g.strokeStyle='#ff875c';g.lineWidth=.14986;g.setLineDash([8/s,4/s]);g.stroke(new Path2D(finding.prior));
    g.strokeStyle='#ffe28d';g.setLineDash([]);g.stroke(new Path2D(finding.current));
    textAt(x,y-50/s,'R5 / R6 · ME99.3','#ffeabc');
  }
  if(finding.net){
    const side=finding.net.endsWith('P')?selected.p:selected.n;
    const path=conductors.get(side);
    g.strokeStyle='#fbdb96b8';g.lineWidth=side.width;
    g.stroke(path[mode==='old'?'old':'path']);
    g.setLineDash([6/s,4/s]);g.lineWidth=1.4/s;g.strokeStyle='#18241c';
    g.stroke(path[mode==='old'?'old':'path']);
    textAt(x,y-42/s,L(selected.z)+' · '+finding.net+' 投影','#ffeabc');
  }
  const d=Math.max(14/s,(finding.suggested_opening_mm?.[1]||.75)*.59);
  g.strokeStyle='#ffca62';g.lineWidth=1.6/s;g.setLineDash([5/s,3/s]);
  g.beginPath();g.arc(x,y,d,0,Math.PI*2);g.stroke();
  g.restore();
  textAt(x,y+d+15/s,finding.label,'#ffda9a');
}
function reviewLinks(){
  const box=$('findings');
  const link=r=>{
    const b=element('button','caseLink',L(r.layer)+' · '+r.label);
    b.onclick=()=>reviewAt(r);
    box.append(b);
  };
  exerciseActions(box);
  alarmLinks(box);
  if(D.margins){
    box.append(element('h3','','高速线与接地焊盘'),element('p','','对比 ME99.3 处的两次布线。修订后，158 个带引脚的镀孔与长槽已纳入筛查。'));
    link(D.margins[0]);
    box.append(element('h3','','六对 PCIe 线待核'),element('p','',D.margins[1]?.pcie?'在第 7 版与第 8 版之间逐对比较。选中后放大到铜边界和局部尺寸。':'这些线从参考板保留。点击查看对应层和不同圆弧精度下的计算结果。'));
    for(const r of D.margins.slice(1))link(r);
  }
  if(D.drillInfo){
    box.append(element('h3','','无独立铜环的同网孔'),element('p','','两只接地孔可在 10 个内层切换逐层孔盘和统一盘径。'));
    for(const key of D.nonfunctional)box.append(holeButton(key));
    box.append(element('h3','','621 对钻孔投影交叠'),element('p','','以下示例孔在平面投影中相交，按已解析的层号没有共同铜层。点开后可以切到配对的孔。'));
    const probe=Object.keys(D.projection)[0];
    for(const key of [probe,...D.projection[probe]])box.append(holeButton(key));
  }
  box.append(element('h3','','五条引出线待复核'),element('p','','两侧参考面共有 22 处推定开窗投影需要复核。点选线名可查看对应孔位。'));
  for(const p of D.pairs)if(p.check){
    const line=element('div','reviewLine');
    line.append(element('code','',p.check[0][0]));
    box.append(line);
    for(const [net,layer,key,x,y] of p.check)link({net,layer,label:key,xy:[x,y]});
  }
  box.append(element('h3','','18 处异网重叠的局部修订'),element('p','','在第 4 版定位，第 5 版单独修改。黄色虚线标出检查位置。尺寸均为本次练习假设。'));
  for(const r of D.reviews.filter(r=>r.object))link(r);
  box.append(element('h3','','五处板边与槽口退让'));
  for(const r of D.reviews.filter(r=>!r.object))link(r);
}

function material(layer,i){
  if(!cache.has(i)&&layer.stream){
    $('loading').textContent='正在展开第 '+i+' 层铜区…';
    show('loading',true);root.dataset.painted='';
    unpackSheet(layer,i);return null;
  }
  show('loading',false);root.dataset.painted=String(i);
  if(!cache.has(i)){
    const regions=(layer.cu||[]).map(([sig,path])=>[sig,new Path2D(path)]);
    const traces=(layer.wires||[]).map(([width,path])=>[width,new Path2D(path)]);
    if(cache.size>=4)cache.delete(cache.keys().next().value);
    cache.set(i,{regions,traces});
  }
  return cache.get(i);
}
function disc(x,y,r,color){
  g.beginPath();g.arc(x,y,r,0,2*Math.PI);g.fillStyle=color;g.fill();
}
function textAt(x,y,name,fill='#dbe9e7',px=11){
  if(C.dataset.printLabels)px=Math.max(px,25);
  const [a,b]=map(x,y);
  if(a<-50||b<-25||a>w+50||b>h+25)return;
  g.save();g.setTransform(device,0,0,device,0,0);
  g.font='600 '+px+'px ui-monospace, Consolas, monospace';
  const size=g.measureText(name).width;
  g.textAlign='center';g.textBaseline='middle';g.fillStyle='#0c171ce8';
  g.fillRect(a-size/2-4,b-px/2-3,size+8,px+6);
  g.fillStyle=fill;g.fillText(name,a,b);g.restore();
}
function traces(p,hot=false){
  if(!matchLayer(p,z))return;
  const color=colors[p.dir.toLowerCase()];
  for(const r of [p.p,p.n]){
    const paths=conductors.get(r);
    const width=Math.max(r.width,(hot?1.65:.68)/s);
    if(hot){
      g.lineWidth=width+1.6/s;g.strokeStyle='#09191c';g.stroke(paths[mode==='old'?'old':'path']);
    }
    g.lineWidth=width;g.strokeStyle=hot?'#edfffe':color;
    if(z!==1){
      if(mode==='both'){
        g.strokeStyle=hot?colors.old:'#a26058';g.lineWidth=width+.75/s;
        g.stroke(paths.old);
      }
      if(!study && !z)g.globalAlpha=hot?1:.83;
      g.lineWidth=width;g.strokeStyle=hot?'#edfffe':color;
      if(study && mode!=='old'){
        g.lineWidth=Math.max(.11938,hot?1.65/s:.68/s);g.stroke(paths.thin);
        g.lineWidth=width;g.stroke(paths.wide);
      }else g.stroke(paths[mode==='old'?'old':'path']);
    }
    if(!study && (!z||z===1))g.stroke(paths.top);
    if(hot && study && mode!=='old'){
      g.lineWidth=Math.max(width,2.2/s);g.strokeStyle=colors.gold;g.stroke(paths.fit);
    }
    g.globalAlpha=1;
    if(hot){
      for(const pt of [r.at,r.bt]){
        disc(...pt,Math.max(.18,2.6/s),'#10181e');
        disc(...pt,Math.max(.12,1.5/s),r===p.p?colors.tx:colors.rx);
      }
    }
  }
}
function annotation(){
  const selectedName=component||'';
  const layer=z||1;
  for(const [name,[x,y,face,fp,box]] of extras){
    const match=selectedName===name;
    const core=study?name==='U1':name==='U_ASIC';
    const cage=study?/^J(1[7-9]|2[0-9]|3[0-2])$/.test(name):/^J\d\d$/.test(name);
    const [x1,y1,x2,y2]=box;
    if(!match && (!($('ids').checked) ||
       ((!core&&!cage) && (face!==layer || (s<base*11 && study) ||
          (Math.max(y2-y1,x2-x1)*s<42)))) )continue;
    const [px,py]=map(x,y);
    if(px<-48||px>w+48||py<-24||py>h+24)continue;
    if(match){
      g.strokeStyle=colors.gold;g.lineWidth=1.6/s;
      g.strokeRect(x1-.9,y1-.9,x2-x1+1.8,y2-y1+1.8);
    }
    if(!study && /^ASIC_/.test(name) && !match)continue;
    if(!match && !selectedName && s>base*3 && ((core && Math.abs(x-185)>1)||cage))continue;
    if(!match && w<490 && s<base*1.2 && !core)continue;
    if(!match && !study && !core && !cage && !/^ASIC_/.test(name) && (x2-x1)*s<name.length*6+10)continue;
    let labelX=x,labelY=match?y2+2+9/s:y;
    if(study && cage && !match){
      labelX=(x1+x2)/2;labelY=(y1+y2)/2;
      if(Math.abs(labelX-185)>85)labelX=labelX<185?x1-10/s:x2+10/s;
      else labelY=labelY<132.5?y1-9/s:y2+9/s;
    }
    textAt(labelX,labelY,core&&!study?'ASIC':name,match?colors.gold:'#d8edf1',core?13:11);
  }
  if(!component && matchLayer(selected,z) && s>base*1.18){
    for(const [pt,k] of [['at','a'],['bt','b']]){
      const [x,y]=selected.p[pt], [dx,dy]=selected.n[pt];
      const [x2,y2]=map((x+dx)/2,(y+dy)/2);
      if(x2>30 && x2<w-30 && y2>25 && y2<h-25)
        textAt((x+dx)/2,(y+dy)/2+(y2<h/2?19:-19)/s,selected.p[k]+'  /  '+selected.n[k],colors.gold);
    }
  }
}
function draw(){
  if(!D || !selected)return;
  g.setTransform(device,0,0,device,0,0);g.clearRect(0,0,w,h);
  g.translate(w/2,h/2);g.scale(s,-s);g.translate(-cx,-cy);
  g.lineJoin='round';g.lineCap='round';
  const left=cx-w/(2*s)-2,right=cx+w/(2*s)+2,bottom=cy-h/(2*s)-2,top=cy+h/(2*s)+2;
  const visible=(x,y)=>!(x<left||x>right||y<bottom||y>top);
  g.fillStyle='#102429';g.strokeStyle='#678481';g.lineWidth=Math.max(.08,1/s);
  g.beginPath();g.roundRect(0,0,370,265,study?2:0);g.fill();g.stroke();
  const layer=D.layers[(z||1)-1];
  if(study){
    const sheet=material(layer,z||1);if(!sheet)return;
    const {regions,traces:other}=sheet;
    if($('copper').checked){
      const plane = z?['#21534b','#644e32']:['#162f32','#203736'];
      const chosen=finding?.kind==='terminal'?finding.wire:'';
      for(const [j,[flag,path]] of regions.entries()){
        g.fillStyle=chosen && layer.owners?.[j]===chosen?'#89753f':plane[flag];
        g.fill(path,'evenodd');
      }
      for(const [width,path] of other){
        g.strokeStyle=z?'#c6ae78':'#426463';
        g.lineWidth=Math.max(width,.5/s);g.stroke(path);
      }
    }
  } else {
    if(z && kind(layer,z)==='gnd' && $('copper').checked){
      g.fillStyle='#275246';g.fillRect(.5,.5,369,264);
    }
    if($('ids').checked)for(const [name,[a,b,face,fp,[x,y,r,t]]]of extras){
      if(!D.parts[name] || (z && z!==face && z!==selected.z))continue;
      g.lineWidth=.7/s;g.strokeStyle='#5b7d82';g.fillStyle=face===44?'#272d32':'#18343b';
      g.fillRect(x,y,r-x,t-y);g.strokeRect(x,y,r-x,t-y);
    }
  }
  if($('copper').checked||finding?.wire==='SG')paintPatch();
  if($('pads').checked && (!z||z===1||z===44)){
    for(const [x,y,p,q,angle,type,face,pattern]of D.pads){
      if(face!==(z||1)||!visible(x,y))continue;
      const color=z?'#e6c583':type===22?'#bca673':'#578583';
      if(pattern){
        g.save();g.translate(x,y);g.fillStyle=color;
        if(!padForms.has(pattern))padForms.set(pattern,new Path2D(D.custom[pattern]));
        g.fill(padForms.get(pattern));g.restore();
      }else if(type===2)disc(x,y,Math.max(p/2,.42/s),color);
      else {
        g.fillStyle=color;
        if(!(angle%180))g.fillRect(x-p/2,y-q/2,p,q);
        else if(!(angle%90))g.fillRect(x-q/2,y-p/2,q,p);
        else {
          g.save();g.translate(x,y);g.rotate(angle*Math.PI/180);g.fillRect(-p/2,-q/2,p,q);g.restore();
        }
      }
    }
  }
  if(D.plated)for(const [drill,faces]of D.plated){
    const [x,y]=drill;
    if(!visible(x,y))continue;
    if($('pads').checked)obround(faces[(!z||z===1)?0:z===44?2:1],'#ceab71');
    if($('vias').checked)obround(drill,'#091319');
  }
  if($('vias').checked){
    const detail=s>base*2.5;
    for(let i=0;i<D.barrels.length;i++){
      const [x,y,start,end,d,ordinary]=D.barrels[i];
      const bare=layerProfiles && z && D.drillInfo?.[i][3].includes(z);
      const size=bare?d:ordinary;
      if((z && (z<start||z>end))||!visible(x,y))continue;
      if(!detail){
        const v=Math.max(.6/s,size*.75);
        g.fillStyle=z?'#95b9ab':'#477071';g.fillRect(x-v/2,y-v/2,v,v);
      }else{
        if(!bare)disc(x,y,size/2,'#b89960');disc(x,y,d/2,'#081014');
      }
    }
  }
  if(study){
    g.strokeStyle='#baaf87';g.fillStyle='#0b1117';g.lineWidth=.8/s;
    g.beginPath();g.roundRect(5.3,249.85,6.3,5.3,2.65);g.fill();g.stroke();
  }
  for(const [x,y,d,name] of D.holes){
    disc(x,y,d/2+.6/s,study?'#bed3cd':'#a68f59');disc(x,y,d/2,'#0a1014');
  }
  for(const pair of D.pairs)traces(pair);
  if(!component&&!finding)traces(selected,true);
  if(hover && hover!==selected)traces(hover,true);
  paintNet(visible);paintAlarm();
  if(finding)markReview();else annotation();
  if(D.power)paintCap();
  if(!finding&&!component)drawSection();
  const size=[.005,.01,.02,.05,.1,.2,.5,1,2,5,10,20,50,100,200].filter(i=>s*i<=82).pop()||.1;
  $('ruler').style.width=(s*size)+'px';
  $('scale').textContent=size+' mm';
  $('factor').textContent=(s/base).toFixed(1)+'×';
}
function redraw(){
  if(!frame)frame=requestAnimationFrame(()=>{frame=0;draw();});
}
const probe=document.createElement('canvas').getContext('2d');
function near(px,py){
  if(z&&!groups.has(z)&&!(!study&&z===1))return null;
  const [x,y]=world(px,py),i=Math.floor(x/8),j=Math.floor(y/8);
  const choices=new Set();
  for(let u=i-1;u<=i+1;u++)for(let v=j-1;v<=j+1;v++){
    for(const p of points.get(u*128+v)||[])if(matchLayer(p,z))choices.add(p);
  }
  // Long lines can cross the radius without a vertex in its bin.
  const all=groups.get(z)||D.pairs;
  for(const p of all){
    const b=p.bbox;
    if(x>b[0]-3 && x<b[2]+3 && y>b[1]-3 && y<b[3]+3)choices.add(p);
  }
  for(const d of [1.2,3,6,10]){
    probe.lineWidth=.12+d/s;
    for(const p of choices){
      for(const r of [p.p,p.n]){
        const paths=conductors.get(r);
        if(z!==1 && probe.isPointInStroke(paths[mode==='old'?'old':'path'],x,y))return p;
        if(!study && (!z||z===1) && probe.isPointInStroke(paths.top,x,y))return p;
      }
    }
  }
  return null;
}
function pointer(e){
  const r=C.getBoundingClientRect();
  return [e.clientX-r.left,e.clientY-r.top];
}
function pinch(){
  const [a,b]=[...grab.values()];
  return {x:(a[0]+b[0])/2,y:(a[1]+b[1])/2,d:Math.max(1,Math.hypot(a[0]-b[0],a[1]-b[1]))};
}
function bind(){
  for(const box of document.querySelectorAll('.filters input'))box.onchange=redraw;
  $('all').onclick=()=>changeLayer(0);
  $('next').onclick=()=>cycle(1);$('prev').onclick=()=>cycle(-1);
  $('plus').onclick=()=>zoom(1.6);$('minus').onclick=()=>zoom(1/1.6);$('home').onclick=home;
  $('fitPair').onclick=()=>{
    if(finding&&!finding.net){reviewAt(finding);return;}
    if(!component && z && !matchLayer(selected,z))changeLayer(selected.z);
    fit(component?extras.get(component)[4]:bounds(selected));
  };
  $('focusLayer').onclick=()=>{
    if(finding&&!finding.net){changeLayer(0);return;}
    const layer=component?extras.get(component)[2]:selected.z;
    changeLayer(z===layer?0:layer);
  };
  for(const b of $('modes').children)b.onclick=()=>{mode=b.dataset.mode;status();redraw();};
  const q=$('search'),list=$('list');
  $('locate').onclick=()=>jump(q.value);
  q.oninput=()=>{
    const v=q.value.toUpperCase().trim();
    $('message').textContent='';
    list.replaceChildren();
    if(v){
      const matches=[...extras.keys(),...index.keys()].filter(key=>key.startsWith(v)).slice(0,6);
      if(/^V[0-9]/.test(v))for(const key of viaIndex.keys()){
        if(matches.length>=6)break;
        if(key.startsWith(v))matches.push(key);
      }
      if(D.terminals && v.length>1 && matches.length<6){
        for(const source of [terminalGroups.keys(),Object.keys(D.terminals)]){
          for(const k of source){
            if(matches.length>=6)break;
            if(k.startsWith(v)&&!index.has(k)&&!matches.includes(k))matches.push(k);
          }
        }
      }
      for(const k of matches){
        const b=element('button','',k);
        b.append(element('small','muted',index.get(k) && k!==index.get(k)?index.get(k):extras.has(k)?'位号':viaIndex.has(k)?'过孔':terminalGroups.has(k)?'网络':D.terminals?.[k]?'引脚':'差分对'));
        b.onclick=()=>jump(k);list.append(b);
      }
    }
    show('list',list.childElementCount>0);
  };
  q.onkeydown=e=>{
    if(e.key==='Enter'&&!e.isComposing){e.preventDefault();jump(q.value);}
    if(e.key==='ArrowDown'&&!list.hidden){e.preventDefault();list.firstChild?.focus();}
    if(e.key==='Escape')show('list',false);
  };
  document.addEventListener('pointerdown',e=>{if(!e.target.closest('.finder'))show('list',false);});
  document.addEventListener('focusin',e=>{if(!e.target.closest('.finder'))show('list',false);});
  C.onwheel=e=>{e.preventDefault();zoom(Math.exp(-e.deltaY*.0018),...pointer(e));};
  C.onpointerdown=e=>{
    C.setPointerCapture(e.pointerId);
    const p=pointer(e);
    grab.set(e.pointerId,p);hover=null;show('hover',false);
    if(grab.size===1){moved=false;drag={x:p[0],y:p[1],cx,cy};}
    if(grab.size===2)moved=true;
  };
  C.onpointermove=e=>{
    const [x,y]=pointer(e);
    $('location').textContent=world(x,y).map(v=>v.toFixed(2)).join(' / ')+' mm';
    if(grab.has(e.pointerId)){
      const prev=grab.size===2?pinch():null;
      grab.set(e.pointerId,[x,y]);
      if(prev){
        const now=pinch();
        zoom(now.d/prev.d,now.x,now.y);
      }else if(drag&&grab.size===1){
        if(Math.hypot(x-drag.x,y-drag.y)>3)moved=true;
        if(moved){cx=drag.cx-(x-drag.x)/s;cy=drag.cy+(y-drag.y)/s;redraw();}
      }
    }else if(e.pointerType==='mouse'){
      const hit=near(x,y);
      if(hover!==hit){hover=hit;redraw();}
      const hint=$('hover');
      show('hover',!!hit);
      if(hit){
        hint.textContent=hit.id+' · '+L(hit.z);
        hint.style.left=Math.min(x+12,w-166)+'px';
        hint.style.top=Math.max(6,y-36)+'px';
      }
    }
  };
  function end(e){
    grab.delete(e.pointerId);
    if(grab.size===1){const [x,y]=[...grab.values()][0];drag={x,y,cx,cy};}
    else drag=null;
    if(!moved && e.type==='pointerup'){
      const hit=near(...pointer(e));
      if(hit)select(hit.id,false);
    }
  }
  C.onpointerup=end;C.onpointercancel=end;
  C.onpointerleave=()=>{hover=null;show('hover',false);$('location').textContent='370 × 265 mm';redraw();};
  C.ondblclick=e=>zoom(2,...pointer(e));
  C.onkeydown=e=>{
    const keys={'Home':home,'+':()=>zoom(1.6),'=':()=>zoom(1.6),'-':()=>zoom(1/1.6),
      'ArrowRight':()=>cycle(1),'ArrowLeft':()=>cycle(-1),'Escape':()=>changeLayer(0)};
    if(Object.hasOwn(keys,e.key)){e.preventDefault();keys[e.key]();}
  };
  $('inspect').onclick=()=>$('report').showModal();
  $('close').onclick=()=>$('report').close();
  new ResizeObserver(resize).observe($('stage'));
}
function report(){
  const rows=study?[
    ['R3F · 对照后的重画','1,024 对差分线的中段重新拟合，共 104.731 米。保留端部的引出、过孔、焊盘位置与原板约束。叠加模式用橙红色显示原线，用金色标出所选线对的新画中段。'],
    ['高速子模型','44 个铜层中 26 层有对象。编辑器回读 2,048 条网络、4,096 个端点和 659,984 条线段。按练习规则检查未报告违规。独立筛查未发现新增跨窗口或同层铜区间距问题。'],
    ['全板参考范围','全局视图按顶面方向显示背景、ME 孔和高速线。单层可查 7,990 个铜区与 94,214 个开窗。全板原生对照文件的 44 层都有几何，其中异形焊盘与两个长槽作了近似。'],
    ['待处理','ME103 和 ME104 周围地铜超出名义板边，L44 有匿名铜区覆盖长圆槽。仍缺叠层签字、残桩、全板电气和装配确认。未进行信号完整性及电源完整性验证。']
  ]:[
    ['R2 · 题面练习','最初只给需求，用逻辑边界表示芯片和接口。R2 将主干中心距从 0.25 mm 调整为 0.35 mm，保留端点与练习规则。'],
    ['核对范围','编辑器回读了 44 个铜层、1,024 对信号、10,240 个线段和 8,204 个孔。显示的电源与控制位置为概念分区，接地层是简化示意。'],
    ['未决项','球位、真实接口和板厂约束都没有进入首稿。当前文件只适合训练，不得用于生产。']
  ];
  if(['R5','R6','R7','R8','R9','R10','R11','R12'].includes(D.mode)){
    rows.splice(2,2,['R5 · 44 层整板修订','独立几何筛查中，5,182 条具名网络的端点各自连通。R4 检出的 18 处异网重叠在 R5 中清除。8,131 个铜区与 240,225 个开窗为 R5 模型。顶部三个选项只切换高速走线，铜区保持 R5。'],
      ['仍需复核','地平面开窗、铜区修订和钻孔均为练习解释。型号、背钻残桩、阻抗、电气规则、供电、热和装配未签核，不可投产。']);
  }
  if(['R6','R7','R8','R9','R10','R11','R12'].includes(D.mode)){
    rows[0]=['R6 · 44 层整板修订','1,024 对差分线的主干合计重画 104.731 米。R6 调整 TSC05_TD1 的两根线，其余 1,023 对保留。练习板包括 836,345 段线及轮廓，9,162 个孔盘和焊盘定义。'];
    rows[1]=['核对范围','编辑器回读 44 个有效铜层。逐根核对了 2,048 根高速线的端子、信号孔和走线层。六对原有 PCIe 的几何净距临近练习阈值，不能放行。'];
  }
  if(D.drillInfo){
    if(D.nativeMasks)rows.push(['按层读回','编辑器逐层和按层组核对 90,054 个孔盘对象。9,436 个孔有 94,360 处无独立铜环，可切到统一盘径作对照。']);
    else rows.push(['逐层孔盘与统一盘径','可用孔号检索 55,673 个过孔。9,436 个孔在十个内层没有独立铜环，编辑器采用统一盘径。这里默认显示原分层孔盘。逐层复算减少十条同网接触，5,182 个具名网仍连通。']);
    rows.push(['互连原理图','KiCad 高速分图共 17 页，逐脚核对 4,096 个引脚。侧栏可查看当前信号在新旧原理图的页码。未覆盖电源或管理电路。']);
    if(D.terminals)rows.push(['全板引脚图 · 43 页','查找全网名或位号加脚号，如 ME99.3。可交叉定位 34,292 个端子，切换铜层追踪同网走线。655 个匿名单脚网保留悬空警告。']);
    if(D.patch){
      rows[0]=['R7 · 顶层接地补强','在 R6 的 U1.E99 与 V1077872 间补一条 0.1524 mm 宽的接地线。全板含轮廓共 836,346 段，重画的 1,024 对高速主干不动。'];
      rows[2]=['两种孔盘模型','统一盘径和逐层孔盘的 5,182 个具名网络均连通。各对象单边内缩 0.0127 mm 后重复检查，原来分离的 U1.E99 恢复连通。此项只考察几何敏感性。'];
    }
    if(D.mode==='R8'){
      rows[0]=['R8 · 六对 PCIe 间距试验','在 R7 的基础上只调整第 5、9、11 层的六对 PCIe 走线。固定两端、线宽及变宽点，控制长度变化。下方可逐对定位铜边界。'];
      rows[1]=['核对范围','第 1 层保留 U1.E99 补线。总计 44 个有铜层，836,346 段线及轮廓。全部 1,024 对 TSC 高速线保持不动。原厂约束、回流和时序仍需复核。'];
    }
    if(D.control){
      const changed=D.mode!=='R9';
      rows[0]=[D.mode+' · 控制网络复核','L24、L28、L42 的 178 个网络共 6,046 条窄线加宽至 0.1143 mm。'+(changed?'L28 同步平移四个折点，复核相邻地层。':'有一条线新增两处地平面开窗投影。')];
      rows[1]=['端点核对','原来六对 PCIe 的局部改线保留。高速收发主干、层序及端子网表未改动。线宽变化会影响阻抗和时序，仍需验证。'];
      if(D.feeds)rows.push(['铜区与搭接','R11 清除 141 块仅点接触的铜片，在已有铜区内画出两条连接。现有 7,990 个铜区和 240,225 个开窗。']);
    }
    if(D.nativeMasks){
      rows[0]=['R12 · 按层去除非功能焊盘','保留 44 层的端子、孔跨度、线框和铜区。控件只切换显示，文件采用逐层孔盘。'];
      rows[2]=['保守连通测试','排除 '+num(D.nativeMasks.excluded)+' 处依赖无环孔壁与铜区相接的连接，余下 '+num(D.nativeMasks.contacts)+' 处同网接触。5,182 个具名网仍各自连通。未验证孔壁质量和加工工艺。'];
    }
    if(D.clockIndex)rows.push(['参考时钟','查 U25.3，在右侧引脚链路中跳转。覆盖 16 对、96 段网络。']);
    if(D.drc)rows.push(['整板练习 DRC · '+num(D.drc.total)+' 条',Object.entries(D.drc.violations).map(([k,n])=>k+' '+num(n)).join(' · ')+'。飞线 '+D.drc.rats+' 条。仍需逐类复核。']);
  }
  if(D.mode==='R5')rows.push(['已退回','L5 的新线 TSC05_TD1N 与 ME99.3 的间距过小，详见第 6 版。']);
  for(const [head,content]of rows)$('findings').append(element('h3','',head),element('p','',content));
  if(['R5','R6','R7','R8','R9','R10','R11','R12'].includes(D.mode))reviewLinks();
  $('findings').append(element('code','','SHA-256  '+D.hash));
}
async function init(){
  const encoded=$('dataset').textContent;
  const bytes=Uint8Array.fromBase64?Uint8Array.fromBase64(encoded):Uint8Array.from(atob(encoded),v=>v.charCodeAt(0));
  const stream=new Blob([bytes]).stream().pipeThrough(new DecompressionStream('gzip'));
  D=await new Response(stream).json();study=['R3F','R5','R6','R7','R8','R9','R10','R11','R12'].includes(D.mode);
  if(D.layers.length!==44||D.pairs.length!==1024)throw Error('incomplete layout');
  if(!study){
    $('modes').children[0].textContent='R2 修订';
    $('modes').children[1].textContent='R1 首稿';
    $('oldLabel').textContent='首稿';
    $('search').placeholder='输入差分对、网络或位号';
  }
  if(['R5','R6','R7','R8','R9','R10','R11','R12'].includes(D.mode)){
    $('modes').children[0].textContent='重画线';
    $('modes').children[1].textContent='原走线';
  }
  $('revision').textContent=D.mode;
  $('origin').textContent=study?'TH6C · 44 层参考练习。图形为平面投影。':'S44 · 题面练习。端点为逻辑位置。';
  $('seal').textContent='SHA-256   '+D.hash.slice(0,16);
  indexData();
  if(D.fill)installMap();
  if(D.power)indexCore();
  if(D.alerts)$('search').placeholder='查网络、引脚、孔或 DRC-编号';
  for(const p of D.pairs)p.bbox=bounds(p);
  selected=pairNames.get(study?'TSC00_TD0':'P01_L0_TX');
  report();bind();status();resize();show('loading',false);
  requestAnimationFrame(()=>root.dataset.ready=D.mode);
}
init().catch(e=>{
  $('loading').textContent='载入失败。请使用支持离线解压的新版浏览器，并确认文件完整。';
  console.error(e);
});
