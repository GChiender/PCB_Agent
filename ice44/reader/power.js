// Preserve the audited route when the reviewer changes face or inspects a via.
const branches=new Map(),controlByPin=new Map(),phaseByRef=new Map(),backCaps=new Map(),supplyBall=new Map();
let lastTap=null;
function indexCore(){
  for(const b of D.power.branches){
    branches.set(b.key,b);
    for(const name of [b.stage,b.choke,b.resistor,b.snubber_c,b.snubber_r])phaseByRef.set(name,b);
    groupItem(controlByPin,'PU2978.'+b.source,b);
  }
  for(const [name,c]of Object.entries(D.power.paths)){
    for(const a of [c.supply,c.ground]){
      for(const key of [a.via,a.ball])groupItem(backCaps,key,a);
      if(!viaIndex.has(a.via)||D.terminals[a.ball][0]!==D.terminals[a.pin][0])throw Error('bad core contact');
    }
  }
  for(const [n,ball]of Object.entries(D.power.sites))supplyBall.set('U1.'+ball,'VDDC_'+n);
}
function openLeg(key){terminalAt(branches.get(key).choke+'.3');}
function supplyQuery(term){
  if(term.startsWith('CORE-')&&branches.has(term.slice(5)))openLeg(term.slice(5));
  else if(term.startsWith('CAP-')&&Object.hasOwn(D.power.paths,term.slice(4)))terminalAt(D.power.paths[term.slice(4)].supply.pin);
  else return false;
  return true;
}
function powerBrief(box){
  box.append(element('h3','','核心供电与去耦'),
    element('p','','输入 CORE-16A 查第 16 路的 A 支路，按辅助绕组的端子顺序前后走查。输入 CAP-C1762 比较两端到 U1 的接触路径。'),
    jumpActions('showChain','16A → 1B',()=>openLeg('16A')),
    jumpActions('showReturn','C1762 接地端',()=>terminalAt('C1762.1')));
}
function capBack(el,key){
  if(!backCaps.has(key))return;
  const group=backCaps.get(key);
  const nav=element('div','drillActions');
  const ordered=group.includes(lastTap)?[lastTap,...group.filter(a=>a!==lastTap)]:group;
  for(const [i,a]of ordered.entries()){
    nav.append(jumpActions(i?'tapBack'+i:'tapBack','去耦 · '+a.pin,()=>terminalAt(a.pin)));
  }
  el.append(nav);
}
function coreDetails(el,key,row){
  if(!D.power)return;
  const ref=key.split('.')[0];
  if(supplyBall.has(key))row('供电功能脚',supplyBall.get(key)+' · 原图 146 页');
  capBack(el,key);
  if(controlByPin.has(key)){
    const nav=element('div','drillActions');
    for(const b of controlByPin.get(key))nav.append(jumpActions('power'+b.key.slice(-1),'支路 '+b.key,()=>openLeg(b.key)));
    el.append(nav);
  }
  if(phaseByRef.has(ref)){
    const b=phaseByRef.get(ref),order=D.power.series,i=order.indexOf(b.key),n=parseInt(b.key,10);
    row('核心电源','PWM '+n+' · '+b.key+' 支路');
    row('分图 / 原图','第 '+(2+Math.floor((n-1)/4))+' 页 / 第 '+(79+n)+' 页');
    row('绕组序号',i+1+' / 32');
    row(b.choke+'.2',b.input_link);
    row(b.choke+'.3',b.output_link);
    row('图面不装',b.snubber_c+' / '+b.snubber_r);
    const nav=element('div','drillActions coreTrack');
    nav.append(jumpActions('powerPrev','← '+(order[i-1]||'起点'),()=>openLeg(order[i-1]),i>0),
       jumpActions('toCoupler',b.choke+'.3',()=>openLeg(b.key)),
       jumpActions('powerNext',(order[i+1]||'终点')+' →',()=>openLeg(order[i+1]),i<31));
    const stages=element('div','drillActions coreTrack');
    for(const [part,title,which]of [['Ctrl','控制','PU2978.'+b.source],['DriveR','串阻',b.resistor+'.1'],
      ['Driver','驱动',b.stage+'.28'],['Switch','开关',b.choke+'.1'],['Output','输出',b.choke+'.4']]){
      const jump=jumpActions('power'+part,title,()=>terminalAt(which));
      jump.title=which;jump.setAttribute('aria-pressed',key===which);
      stages.append(jump);
    }
    el.append(nav,stages,element('p','muted','箭头按辅助连接的引脚顺序跳转。各支路的 4 脚汇入同一条核心电源网。'));
  }
  if(!Object.hasOwn(D.power.paths,ref))return;
  const links=D.power.paths[ref];
  const a=key===links.supply.pin?links.supply:links.ground;
  lastTap=a;
  row('核心去耦',ref+' · 原图 '+links.page+' 页');
  row('至 U1',a.direct?'同一过孔直连':'经 '+a.path.slice(1,-2).join(' → '));
  row('平面偏移',a.offset_mm.toFixed(6)+' mm');
  row('同级候选路径',String(a.alternatives));
  const nav=element('div','drillActions coreTrack');
  for(const [which,label]of [['supply','供电'],['ground','接地']]){
    const b=jumpActions(which+'Link',label+' · '+links[which].pin,()=>terminalAt(links[which].pin));
    b.setAttribute('aria-pressed',links[which]===a);nav.append(b);
  }
  const follow=element('div','drillActions coreTrack');
  follow.append(jumpActions('capVia','孔 '+a.via,()=>viaAt(a.via,44)),
                jumpActions('capBall','球 '+a.ball,()=>terminalAt(a.ball,1)));
  el.append(nav,follow,element('p','muted','蓝圈标出过孔。偏移从焊盘中心量到孔心。先选接触步数最少的路径，同级再按偏移排序。无法据此判断实际电流分布。'));
}
function paintCap(){
  if(!lastTap||z!==44||finding?.label!==lastTap.pin)return;
  const [x,y]=D.barrels[viaIndex.get(lastTap.via)];
  g.save();g.beginPath();g.strokeStyle='#64c8ff';g.lineWidth=2.4/s;
  g.arc(x,y,Math.max(11/s,.295),0,Math.PI*2);g.stroke();g.restore();
  textAt(x,y-.31-17/s,lastTap.via,'#98d9ff',12);
}
