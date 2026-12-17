'use strict';
// Optional R6 pin index. Geometry stays in board coordinates, status switches by copper layer.
const terminalGroups=new Map(),devicePins=new Map(),viaGroups=new Map();
let overlayKey='',overlayPaths=[];
function groupItem(groups,name,thing){
  if(!groups.has(name))groups.set(name,[]);
  groups.get(name).push(thing);
}
function addTerminals(){
  if(!D.terminals)return;
  for(const [pin,[net]] of Object.entries(D.terminals)){
    groupItem(devicePins,pin.split('.')[0],pin);
    groupItem(terminalGroups,net,pin);
  }
  for(const [id,net] of D.drillInfo)groupItem(viaGroups,net,id);
  if(terminalGroups.size!==5837 || devicePins.size!==8311 || D.pinMapPages!==43)throw Error('missing terminal map');
}
function terminalAt(key,layer){
  const [wire,x,y,side]=D.terminals[key];
  $('pads').checked=true;
  reviewAt({kind:'terminal',label:key,wire,xy:[x,y],layer:layer||side});
}
function jumpActions(id,label,fn,active=true){
  const b=element('button','',label);
  b.id=id;
  b.disabled=!active;
  b.onclick=fn;
  return b;
}
function contactLinks(el,pins,title){
  if(!D.terminals || !pins?.length)return;
  const wrap=element('details','launch');
  wrap.id='terminalLinks';
  wrap.append(element('summary','',title+' · '+num(pins.length)));
  const block=element('div','pinSet');
  const render=term=>{
    block.replaceChildren();
    const matches=term?pins.filter(pin=>pin.includes(term)||D.terminals[pin][0].includes(term)):pins;
    for(const pin of matches.slice(0,12)){
      const [net,,,,page]=D.terminals[pin];
      const b=element('button','contactJump',pin+' · '+net);
      b.title='引脚图第 '+page+' 页';
      b.onclick=()=>terminalAt(pin);
      block.append(b);
    }
    if(!matches.length)block.append(element('p','muted','没有匹配的引脚。'));
    if(matches.length>12)block.append(element('p','muted','已显示 '+num(matches.length)+' 项中的前 12 项。'));
  };
  if(pins.length>12){
    const f=element('input','pinFilter');
    f.type='search';
    f.placeholder='筛选位号、脚号或网络';
    f.setAttribute('aria-label',f.placeholder);
    f.oninput=()=>render(f.value.trim().toUpperCase());
    wrap.append(f);
  }
  render('');
  wrap.append(block);
  el.append(wrap);
}
function terminalDetails(el,r,row){
  const [net,,,side,page,unit,through]=D.terminals[r.label];
  const links=terminalGroups.get(net),at=links.indexOf(r.label);
  const drills=viaGroups.get(net)||[];
  const active=net===r.wire && z===side;
  row('网络',net);
  row('全板引脚图','第 '+page+' 页 · 单元 '+unit);
  row('同网端子',num(at+1)+' / '+num(links.length));
  row('同网过孔',num(drills.length));
  row('元件装配面',L(side));
  if(through)row('镀孔或镀槽','L01 – L44');
  const actions=element('div','drillActions');
  function shift(inc){terminalAt(links[(at+inc+links.length)%links.length]);}
  actions.append(jumpActions('pinPrev','上一脚',()=>shift(-1),links.length>1),
    jumpActions('pinNext','下一脚',()=>shift(1),links.length>1));
  if(index.has(net))actions.append(jumpActions('pinPair','回到差分对',()=>select(index.get(net))));
  if(!active)actions.append(jumpActions('pinFace','回装配面',()=>terminalAt(r.label)));
  el.append(actions);
  el.append(element('p','muted',!active&&!through?'虚线圈仅标焊盘投影。当前层高亮同网铜，切层后可继续追踪。':
    net.startsWith('ANON_')?'匿名单脚网，原理图全局标签悬空，尚未获确认。':'金色高亮当前层的同网对象。切换层号可保留此网络。'));
  coreDetails(el,r.label,row);
  joinControls(el,r,row);
  contactLinks(el,links,'同网引脚');
  if(drills.length){
    const more=element('details','launch');
    more.append(element('summary','','同网孔位示例 · '+Math.min(drills.length,6)));
    for(const id of drills.slice(0,6))more.append(holeButton(id));
    el.append(more);
  }
  $('fitPair').textContent='重定位';$('focusLayer').textContent='退出端子';
}
function paintNet(visible){
  if(finding?.kind!=='terminal')return;
  const wire=finding.wire;
  if(overlayKey!==wire){
    overlayKey=wire;
    overlayPaths=(D.conductors[wire]||[]).map(([layer,width,d])=>[layer,width,new Path2D(d)]);
  }
  g.save();
  g.strokeStyle='#ffda72';
  for(const [layer,width,path] of overlayPaths)if(z===layer){g.lineWidth=Math.max(width,1.4/s);g.stroke(path);}
  if(index.has(wire)){
    const pair=pairNames.get(index.get(wire));
    const side=pair.p.net===wire?pair.p:pair.n;
    const paths=conductors.get(side);
    g.lineWidth=Math.max(side.width,1.55/s);
    if(pair.z===z)g.stroke(mode==='old'?paths.old:paths.path);
    if(z===1 && paths.top)g.stroke(paths.top);
  }
  for(const contact of terminalGroups.get(wire)){
    const [,x,y,face,,,through]=D.terminals[contact];
    if(!visible(x,y))continue;
    if(through){
      g.beginPath();g.lineWidth=1.5/s;g.arc(x,y,Math.max(.28,3/s),0,Math.PI*2);g.stroke();
    }else if(z===face)disc(x,y,Math.max(.095,1.9/s),'#ffda72');
  }
  if($('vias').checked)for(const id of viaGroups.get(wire)||[]){
    const i=viaIndex.get(id);
    const [x,y,a,b,d,size]=D.barrels[i];
    if(a<=z && z<=b && visible(x,y)){
      const bare=layerProfiles && D.drillInfo[i][3].includes(z);
      const outer=(bare?d:size)/2;
      g.lineWidth=1.5/s;
      g.beginPath();g.arc(x,y,Math.max(outer,2/s),0,2*Math.PI);g.stroke();
    }
  }
  g.restore();
}


let reinforce=true;
function joinControls(el,r,row){
  const link=D.clockIndex?.[r.wire];
  if(link){
    row('参考时钟','第 '+(link.part+1)+' 段 · '+link.length.toFixed(4)+' mm');
    row('走线层',link.layers.map(L).join(' / '));
    const strip=element('div','clockChain');
    link.pins.forEach((pin,i)=>{
      const b=jumpActions('stage'+i,pin,()=>terminalAt(pin));
      b.className='stageClock';
      b.title=D.terminals[pin][0];
      b.setAttribute('aria-pressed',pin===r.label);
      strip.append(b);
    });
    el.append(strip,element('p','muted','每行是一段独立网络。行间跨过 0 Ω 电阻或 10 nF 电容。长度只计平面铜线，未核时延。'));
  }
  if(D.patch?.site!==r.label)return;
  row('L01 新增地线','宽 '+D.patch.width_mm.toFixed(4)+' mm');
  row('原搭接深度',D.patch.overlap_mm.toFixed(6)+' mm');
  const toggle=jumpActions('showPatch',reinforce?'隐藏补线，查看 R6':'恢复 R7 补线',()=>{
    reinforce=!reinforce;
    if(z!==1)terminalAt(r.label);
    else{status();redraw();}
  });
  toggle.setAttribute('aria-pressed',reinforce);
  const bar=element('div','drillActions');
  bar.append(toggle,holeButton(D.patch.via));
  el.append(bar,element('p','muted','在第 1 层切换补线。两套孔盘模型均复查了同网接触，其他层仅供追踪。'));
}
function paintPatch(){
  if(!D.patch||!reinforce||(z&&z!==1))return;
  const {a,b,width_mm}=D.patch;
  g.save();
  g.lineCap='round';
  g.strokeStyle=finding?.wire==='SG'?'#ffda72':'#edb871';
  g.lineWidth=Math.max(width_mm,1/s);
  g.beginPath();g.moveTo(...a);g.lineTo(...b);g.stroke();g.restore();
}
const alertTitle={'shorted nets':'异网净距','broken net':'搭接不足','thin copper':'线宽低于练习值','pair hole':'钻孔投影重叠'};
function alertAt(uid){
  const [name,xy,layer,objects]=D.alerts[uid-1];
  $('vias').checked=true;$('pads').checked=true;
  reviewAt({kind:'alarm',xy,layer,objects,name,label:'DRC-'+uid,uid});
}
function alarmControls(el,r,row){
  row('编辑器报告',alertTitle[r.name]||r.name);
  row('规则',r.name);drillNumbers(row,r);
  const nav=element('div','drillActions');
  const n=D.alerts.length;
  nav.append(jumpActions('alarmPrev','上一条',()=>alertAt((r.uid+n-2)%n+1)),
    jumpActions('alarmNext','下一条',()=>alertAt(r.uid%n+1)));
  el.append(nav);
  if(D.webs && r.name==='pair hole')drillProfile(el,r.objects.map(o=>o[1]),r.layer);
  const links=element('div','drillActions');
  for(const [wire,key,src,width] of r.objects){
    row(src+' · '+key,wire);
    if(width!=null)row('原生线宽',width.toFixed(6)+' mm');
    if(viaIndex.has(key))links.append(holeButton(key));
    else if(D.terminals[key]||terminalGroups.has(wire)){
      const b=element('button','contactJump','查 '+(D.terminals[key]?key:wire));
      b.onclick=()=>terminalAt(D.terminals[key]?key:terminalGroups.get(wire)[0]);
      links.append(b);
    }
  }
  el.append(links,element('p','muted',r.name==='pair hole'?
    '钻孔投影相交，两孔未共用铜层。需另核钻深与公差。':'黄色圈标出相关对象的导航位置，不能用它测量最近间距。编辑器使用统一孔盘。'));
  $('fitPair').textContent='重定位';$('focusLayer').textContent='退出定位';
}
function alarmLinks(box){
  if(D.patch){
    const b=element('button','holeJump','L01 · U1.E99');
    b.onclick=()=>terminalAt(D.patch.site);
    box.append(element('h3','','地线补强'),b);
  }
  if(D.clockIndex){
    const b=element('button','holeJump','U25.3 至 U1.DF100');
    b.onclick=()=>terminalAt('U25.3');
    box.append(element('h3','','沿时钟链路查看'),b);
  }
  if(!D.alerts)return;
  box.append(element('h3','','编辑器报告定位'),element('p','','从任一类别的首条开始，或直接搜索编号，如 DRC-1。编号仅对应当前版。'));
  for(const [k,n]of Object.entries(D.drc.violations)){
    const uid=D.alerts.findIndex(row=>row[0]===k)+1;
    const b=element('button','holeJump',(alertTitle[k]||k)+' · '+num(n));
    b.onclick=()=>alertAt(uid);box.append(b);
  }
}
function paintAlarm(){
  if(finding?.kind!=='alarm')return;
  g.save();
  paintDrills(finding);
  for(const [,,,width,ends]of finding.objects){
    if(!ends)continue;
    g.strokeStyle='#ffcf72';g.lineWidth=Math.max(width,2/s);g.lineCap='round';g.beginPath();
    g.moveTo(...ends[0]);g.lineTo(...ends[1]);g.stroke();
  }
  g.restore();
}

function pciNumbers(el,r,row){
  const info=r.pcie;
  row('第 7 版净距',info.before.toFixed(6)+' mm');
  row('第 8 版净距',info.after.toFixed(6)+' mm');
  row('最大平面位移',(info.movement*1000).toFixed(4)+' μm');
  row('最大线长变化',(info.length*1e6).toFixed(3)+' nm');
  const bar=element('div','drillActions');
  for(const [id,label,prior]of [['pciEarlier','第 7 版',true],['pciCurrent','第 8 版',false]]){
    const b=jumpActions(id,label,()=>reviewAt({...r,prior,xy:prior?info.priorHint:info.currentHint}));
    b.setAttribute('aria-pressed',prior===!!r.prior);
    bar.append(b);
  }
  el.append(bar,element('p','muted','选中版本后定位到该版最小净距。两端点标出离散铜边界，数字为线段模型计算值。线长变化只比较 XY，未验证阻抗或时延。'));
}
function measurePci(r){
  const o=r.pcie;
  const lines=r.prior?o.previous:o.current;
  const [a,b]=r.prior?o.oldMarks:o.marks;
  const [x,y]=r.xy;
  const tone=r.prior?'#ef9164':'#62dabb';
  g.save();
  g.strokeStyle=tone;
  for(const [width,path]of lines){g.lineWidth=width;g.stroke(new Path2D(path));}
  g.strokeStyle='#ffe293';g.lineWidth=1.6/s;g.setLineDash([]);
  g.beginPath();g.moveTo(...a);g.lineTo(...b);g.stroke();
  for(const pin of [a,b])disc(...pin,3.4/s,'#ffe293');
  const label=r.prior?'R7':'R8',val=r.prior?o.before:o.after;
  const m=.5*Math.abs(a[1]-b[1])+19/s;
  textAt(x,y+m,label+'  '+(val*1000).toFixed(3)+' μm','#ffe298',13);
  textAt(x,y-m,r.label+' / '+r.mate,tone,11);
  g.restore();
}

function mdcAt(previous=false,plane=28){
  const p=D.control;
  reviewAt({kind:'balance',label:p.net,xy:[204.349858,102.090728],layer:plane,previous,title:'R9 与 R10 · 横移四个折点'});
}
function fragmentAt(i){
  const j=(i+D.dryPoints.length)%D.dryPoints.length;
  reviewAt({...D.dryPoints[j],kind:'island',label:'DOT-'+(j+1),i:j,title:'只有点接触 · 已移除的铜片'});
}
function feedAt(pin){
  reviewAt({...D.feeds[pin],kind:'feed',label:pin,layer:1,title:'端子和铜区的显式连接'});
}
function exerciseActions(box){
  if(D.power)powerBrief(box);
  if(D.webs)webBrief(box);
  if(!D.control)return;
  box.append(element('h3','','控制线与参考面'),
    element('p','','在 L28 切换 R9 与 R10，查看两侧过孔净距。切到 L27 或 L29 看走线投影。'),
    jumpActions('balanceCase','L28 · '+D.control.net,()=>mdcAt(D.mode==='R9')));
  if(D.recess){
    box.append(element('h3','','背钻与层间投影'),
      element('p','','4,330 个孔位与 21 张表逐项匹配。原孔外径之外增加的 95 对投影用 BD-编号查询。'),
      jumpActions('firstRecess','BD-1 · 额外投影',()=>recessAt(0)),
      jumpActions('minRecess','L12 · 铜距最小处',()=>viaAt('V271716',12)));
  }
  if(!D.feeds)return;
  box.append(element('h3','','仅点接触的铜片'),
    element('p','','原铜区的 207 组点接触，按 DOT-编号导航。黄色描边重现 R11 已移除的小铜片。'),
    jumpActions('dryCase','查看 207 组点接触',()=>fragmentAt(0)),
    element('h3','','显式连接线'));
  for(const name of Object.keys(D.feeds))box.append(jumpActions('feed'+name.split('.')[0],name,()=>feedAt(name)));
}
function exerciseDetails(el,r,row){
  if(r.kind==='web')return webDetails(el,r,row);
  if(r.kind==='tile')return cellDetails(el,r,row);
  if(r.kind==='projection')return recessControls(el,r,row);
  const nav=element('div','drillActions');
  let text='';
  if(r.kind==='balance'){
    const p=D.control,ds=r.previous?p.before_mm:p.after_mm;
    row('比较版本',r.previous?'R9':'R10');
    row('铜线宽度','0.114300 mm');
    for(let i=0;i<2;i++)row(p.vias[i]+' 净距',ds[i].toFixed(6)+' mm');
    row('平面长度',p.length_mm.toFixed(6)+' mm');
    row('每轴移动量',r.previous?'0 mm':(p.delta_per_axis_nm/1e6).toFixed(6)+' mm');
    for(const prior of [true,false])nav.append(jumpActions(prior?'beforeMove':'afterMove',prior?'第 9 版':'第 10 版',()=>mdcAt(prior,r.layer),prior!==r.previous));
    for(const n of [27,28,29])nav.append(jumpActions('plane'+n,L(n),()=>mdcAt(r.previous,n),n!==r.layer));
    text='金色为对照走线。蓝圈为两侧孔盘外缘，虚线标出 V272527 的地平面开窗。保持总长和折线方向，消除两处新增投影。';
  }else if(r.kind==='island'){
    row('接触关系',(r.i+1)+' / '+D.dryPoints.length);
    for(const name of r.objects)row(D.removedShapes[name]?'已移除铜片':'关联铜区',name);
    nav.append(jumpActions('dryPrev','上一组',()=>fragmentAt(r.i-1)),jumpActions('dryNext','下一组',()=>fragmentAt(r.i+1)));
    text='标记点来自 R10 几何。两块铜只在点上相遇，接触面积为零。R11 删去了没有其他接触的小铜片。';
  }else{
    row('网络',r.wire);row('连接线宽','0.3810 mm');row('新增铜面积','0 mm²');
    row('盘面重合','0.6580632 mm²');
    nav.append(jumpActions('showFeedPin','查看引脚',()=>terminalAt(r.label)));
    text='金色为新画的显式连接，原有铜区完整覆盖这条线。端子形状与原有铜边界不变。';
  }
  el.append(nav,element('p','muted',text));
  $('fitPair').textContent='重定位';$('focusLayer').textContent='退出定位';
}
function paintExercise(r){
  if(r.kind==='web')return paintWeb(r);
  if(r.kind==='tile')return paintCell(r);
  if(r.kind==='projection')return projectBores(r);
  g.save();g.lineCap='round';g.lineJoin='round';g.strokeStyle='#ffda78';
  if(r.kind==='balance'){
    const p=D.control,pts=r.previous?p.old_nm:p.new_nm;
    g.beginPath();
    for(const [i,[x,y]]of pts.entries()){
      if(i)g.lineTo(x/1e6,y/1e6);else g.moveTo(x/1e6,y/1e6);
    }
    g.lineWidth=.1143;g.stroke();
    g.strokeStyle='#193b3c';g.lineWidth=1/s;g.stroke();
    for(const [i,id]of p.vias.entries()){
      const [x,y,a,b,d,w]=D.barrels[viaIndex.get(id)];
      g.setLineDash([]);g.beginPath();g.arc(x,y,w/2,0,Math.PI*2);
      g.lineWidth=1.6/s;g.strokeStyle='#88c7ff';g.stroke();
      if(i===0){
        g.setLineDash([6/s,4/s]);g.beginPath();g.arc(x,y,.3429,0,Math.PI*2);
        g.strokeStyle='#f89880';g.stroke();
      }
      textAt(x,y+(i===0?.278:-.29),id,'#c9e8ff');
    }
  }else if(r.kind==='island'){
    for(const name of r.objects)if(D.removedShapes[name]){
      const path=new Path2D(D.removedShapes[name]);
      g.lineWidth=2/s;g.stroke(path);g.fillStyle='#ffd06140';g.fill(path);
    }
    g.fillStyle='#fff';g.beginPath();g.arc(...r.xy,3/s,0,Math.PI*2);g.fill();
  }else{
    g.lineWidth=r.width;g.beginPath();g.moveTo(...r.xy);g.lineTo(...r.end);g.stroke();
    g.strokeStyle='#153038';g.lineWidth=1.5/s;g.setLineDash([5/s,4/s]);g.stroke();
  }
  g.restore();
}
function drillPair(r){
  if(r.name!=='pair hole')return;
  const rows=r.objects.map(([,id])=>D.barrels[viaIndex.get(id)]);
  if(rows.length!==2||rows.some(v=>!v))throw Error('drill pair attribution');
  return rows;
}
function drillNumbers(row,r){
  const holes=drillPair(r);
  if(!holes)return;
  const [a,b]=holes;
  for(const [j,h]of holes.entries())row(r.objects[j][1],L(h[2])+' – '+L(h[3])+'　Ø '+h[4].toFixed(4));
  row('孔心距',Math.hypot(a[0]-b[0],a[1]-b[1]).toFixed(6)+' mm');
  row('共用铜层',Math.max(a[2],b[2])>Math.min(a[3],b[3])?'无':'请检查');
}
function paintDrills(r){
  const holes=drillPair(r);
  if(!holes)return;
  for(const [i,[x,y,start,end,d]]of holes.entries()){
    const c=i?'#8fd6ff':'#ffd078';
    g.strokeStyle=c;g.lineWidth=2/s;
    g.beginPath();g.arc(x,y,d/2,0,2*Math.PI);g.stroke();
    textAt(x,y+(i?-1:1)*(.22+12/s),L(start)+'–'+L(end),c);
  }
}

function recessAt(n,back=false){
  const i=(n+D.expanded.length)%D.expanded.length;
  const [key,mate,gap]=D.expanded[i],m=D.recess[key];
  const [x,y]=D.barrels[viaIndex.get(key)],rear=D.barrels[viaIndex.get(mate)];
  $('vias').checked=true;
  reviewAt({kind:'projection',label:'BD-'+(i+1),i,xy:[x,y],key,mate,gap,back,layer:back?rear[2]:m.direction[0],title:'额外投影 · 推定背钻范围'});
}
function residual(row,m){
  if(!m.requirement)return;
  const r=m.requirement;
  row('图面残桩要求',r.nominal_mil+' ± '+r.tolerance_mil+' mil');
  row('换算 · 未实测',r.window_mm.map(v=>v.toFixed(4)).join(' – ')+' mm');
}
function recessControls(el,r,row){
  const mark=D.recess[r.key],rear=D.barrels[viaIndex.get(r.mate)];
  row('新增投影',(r.i+1)+' / '+D.expanded.length);
  row(r.key,mark.net);
  row(r.mate,D.drillInfo[viaIndex.get(r.mate)][1]);
  row('扩大投影的径向交叠',(-r.gap*1e3).toFixed(3)+' µm');
  row('两孔跨度',mark.span.map(L).join('–')+' / '+[rear[2],rear[3]].map(L).join('–'));
  row('共用铜层','无');
  if(D.webs)drillProfile(el,[r.key,r.mate],r.layer);
  residual(row,mark);
  const controls=element('div','drillActions');
  controls.append(jumpActions('lastRecess','上一组',()=>recessAt(r.i-1)),
    jumpActions('nextRecess','下一组',()=>recessAt(r.i+1)),
    jumpActions('frontRecess',L(mark.direction[0])+' · 正面孔组',()=>recessAt(r.i,false),r.back),
    jumpActions('rearRecess',L(rear[2])+' · 背面孔组',()=>recessAt(r.i,true),!r.back),
    holeButton(r.key),holeButton(r.mate));
  el.append(controls,element('p','muted','金圈标出推定刀具外径，蓝圈标出另一孔径。虚线表示该孔不跨当前层。此处按两维投影对照，另需复核轴向公差。'));
  $('fitPair').textContent='重定位';$('focusLayer').textContent='退出定位';
}
function recessData(el,r,row){
  if(!D.recess)return;
  const m=D.recess[r.label];
  const controls=element('div','drillActions');
  if(m){
    const [from,to,keep]=m.direction;
    row('背钻表匹配 · 推定',L(from)+' → '+L(to));
    row('不可切到',L(keep));
    residual(row,m);
    row('参考外径',m.diameter.toFixed(4)+' mm');
    controls.append(jumpActions('protectedRecess',L(keep)+' · 保护层',()=>viaAt(r.label,keep),z!==keep));
    if(m.closest){
      const [level,part,d]=m.closest;
      row('最小模型净距',d.toFixed(6)+' mm');
      row('相邻铜',L(level)+' · '+part);
      controls.append(jumpActions('closestRecess',L(level)+' · 最近处',()=>viaAt(r.label,level),z!==level));
    }else row('最小模型净距','> 0.25 mm');
    el.append(element('p','muted','橙色虚圈按表中外径标注，只在推定经过层显示。净距采用'+(D.nativeMasks?'逐层孔盘':'统一孔盘')+'，实际残桩未测量。'));
  }
  for(const [i,[a,b]] of D.expanded.entries()){
    if(a===r.label||b===r.label)controls.append(jumpActions('exploreBD'+i,'看投影 BD-'+(i+1),()=>recessAt(i,r.label===b)));
  }
  if(controls.childElementCount)el.append(controls);
}
function markBore(r){
  const m=D.recess?.[r.label];
  if(!m)return;
  const [from,to]=m.direction;
  if(z<Math.min(from,to)||z>Math.max(from,to))return;
  g.save();
  g.strokeStyle='#ff9363';g.lineWidth=2.3/s;g.setLineDash([8/s,3/s]);
  g.beginPath();g.arc(...r.xy,m.diameter/2,0,Math.PI*2);g.stroke();
  if(m.ray?.layer===z){
    const [a,b]=m.ray.endpoints;
    g.setLineDash([]);g.strokeStyle='#fff193';g.lineWidth=2.5/s;
    g.beginPath();g.moveTo(...a);g.lineTo(...b);g.stroke();
    for(const pt of [a,b])disc(...pt,4/s,'#fff193');
    const offset=(b[1]>=r.xy[1]?1:-1)*.36;
    textAt(r.xy[0],r.xy[1]+offset,(m.closest[2]*1000).toFixed(3)+' μm','#ffef73',14);
  }
  g.restore();
}
function projectBores(r){
  g.save();
  const first=D.recess[r.key];
  for(const [i,k] of [r.key,r.mate].entries()){
    const [x,y,start,end,d]=D.barrels[viaIndex.get(k)];
    const tone=i?'#74d6ff':'#ffce68';
    g.strokeStyle=tone;g.lineWidth=2.7/s;
    g.setLineDash(z<start||z>end?[6/s,5/s]:[]);
    g.beginPath();g.arc(x,y,(i?d:first.diameter)/2,0,Math.PI*2);g.stroke();
    const above=(D.barrels[viaIndex.get(r.mate)][1]>=r.xy[1])===Boolean(i);
    textAt(x,y+(above?1:-1)*.32,k+'  '+L(start)+'–'+L(end),tone,13);
  }
  g.restore();
}
function markReinforcement(){
  const {a,b,width_mm}=D.patch;
  g.save();
  g.lineCap='round';g.strokeStyle=reinforce?'#5a2d11':'#ffccc0';g.lineWidth=2/s;
  g.setLineDash(reinforce?[]:[4/s,4/s]);
  if(reinforce){
    g.strokeStyle='#ff8e38';g.lineWidth=width_mm;g.beginPath();g.moveTo(...a);g.lineTo(...b);g.stroke();
    const bore=D.barrels[viaIndex.get(D.patch.via)][4];
    disc(...b,bore/2,'#081014');
    g.strokeStyle='#582b21';g.lineWidth=1.5/s;
  }
  g.beginPath();g.moveTo(...a);g.lineTo(...b);g.stroke();
  g.restore();
}
