
// The inspector reads evaluated paths. It cannot change or regenerate the board.
(()=>{
 const data=JSON.parse($('portEvidence').textContent),rows=data.nets;
 const eq=(id,txt)=>{$(id).textContent=txt};
 const statuses={BLOCK:'拦截',REVIEW:'需复核',PASS:'筛查通过',INVALID:'资料无效'};
 const roles={supply:'供电',return:'地与回流',signal:'信号',differential:'差分信号',controlled:'受控信号',unused:'预留空脚',switch:'开关节点'};
 const plans={point:'单接口',star:'独立分支',internal:'板内',plane:'参考平面',rail:'供电支路',open:'保持悬空',bus:'共享总线'};
 const titles={current:'盲测稿',original:'原版'};
 const graph=$('pgGraph'),edges=$('pgEdges'),pins=$('pgNet'),group=$('pgGroup');
 const fixed=w=>w==null?'无线段':w.toFixed(3)+' mm',joined=a=>a.join('、'),pad=a=>a.length?joined(a):'无';
 const clean=a=>a.split('.').at(0);
 const titleKey=k=>k.startsWith('t')?'线段':k.startsWith('v')?'过孔':'铺铜';
 const layout={
  input:['输入校验',3,1,1,3],terminals:['核对端点',3,2,2,3],
  invalid:['资料无效',5,2,2,1],
  single:['单个接口',1,3,3,1],open:['预留空脚',2,3,3,2],
  topology:['跨口分路',3,3,3,3],plane:['参考平面',4,3,3,4],
  internal:['板内网络',5,3,3,5],width:['检查线宽',3,4,4,3],
  electrical:['电气复核',3,5,5,3],block:['拦截',1,6,6,1],
  review:['需复核',3,6,6,3],accept:['筛查通过',5,6,6,5]
 };
 let side='current',row,d,f,pick,live=[],pending=0;
 const buttons={},links=[],quick=new Map(),views=new Map(rows.map(n=>[n.id,n]));
 const counts=data.current;
 const sources={current:data.native.current.results,original:data.native.original.results};
 let trialCount=0;
 for(const r of Object.values(sources))for(const item of Object.values(r))trialCount+=Object.keys(item.cases).length;
 eq('pgEngine','LangGraph '+data.version);
 eq('pgSource','1 号 Windows 主机用 KiCad '+counts.kicad+' 在内存副本中逐件断开，对照分层铜形计算。两版共 '+trialCount+' 次，端口引脚连通结果逐项相符。未重铺铜，未保存试验板。');
 eq('pgCounts','盲测稿 '+counts.tracks.toLocaleString('en-US')+' 段中，'+counts.over+' 段超过原版全板最大值 '+fixed(data.baseline)+'。其中 '+counts.port_over+' 段位于 '+counts.port_wide_nets+' 个接口网络，均为供电或地。');
 function tally(){
  const s=data[side];
  $('pgTally').replaceChildren(...['BLOCK','REVIEW','PASS'].map(k=>{
   const tag=el('div','',strong(String(s.port_decisions[k]||0)),statuses[k]);
   tag.dataset.status=k;return tag
  }),el('span','',titles[side]+' · '+s.ports+' 个接口网络，按网络计数'));
 }
 function draw(){
  pending=0;
  const vertical=getComputedStyle(graph).getPropertyValue('--stack').trim()==='1';
  const box=graph.getBoundingClientRect(),points={};
  for(const [k,b] of Object.entries(buttons)){
   const r=b.getBoundingClientRect();
   points[k]=vertical?[r.top-box.top,r.bottom-box.top,r.x+r.width/2-box.x]:
                      [r.left-box.left,r.right-box.left,r.y+r.height/2-box.y]
  }
  const coord=(x,y)=>vertical?y+' '+x:x+' '+y;
  for(const [a,b,line] of links){
   const [,x,y]=points[a],[u,,v]=points[b],gap=u-x;
   const left=x+.45*gap,right=x+.55*gap;
   line.setAttribute('d','M'+coord(x,y)+' C'+coord(right,y)+' '+coord(left,v)+' '+coord(u-2,v)+
      ' M'+coord(u-7,v-3)+' L'+coord(u-2,v)+' '+coord(u-7,v+3));
  }
 }
 function redraw(){if(!pending)pending=requestAnimationFrame(draw)}
 for(const [name,[title,r,c,mr,mc]] of Object.entries(layout)){
  if(!data.graph.nodes.includes(name))throw Error('分路节点缺失 '+name);
  const b=button('',()=>explain(name));buttons[name]=b;b.dataset.node=name;
  b.setAttribute('aria-label',title);b.setAttribute('aria-controls','pgExplanation');
  b.style.cssText='--row:'+r+';--col:'+c+';--mrow:'+mr+';--mcol:'+mc;
  if(title.length===4)b.append(el('span','',title.slice(0,2)),el('span','',title.slice(2)));
  else b.textContent=title;
  graph.append(b)
 }
 for(const [a,b] of data.graph.edges){
  if(!buttons[a]||!buttons[b])continue;
  const path=document.createElementNS('http://www.w3.org/2000/svg','path');
  edges.append(path);links.push([a,b,path])
 }
 new ResizeObserver(redraw).observe(graph);
 function highlight(){
  live=d.path;
  for(const [name,b] of Object.entries(buttons)){
   const hot=live.includes(name);
   b.dataset.live=String(hot);
   b.setAttribute('aria-label',layout[name][0]+(hot?'，实际执行':'，未执行'));
  }
  for(const [a,b,p] of links){
   const i=live.indexOf(a);
   p.dataset.on=String(i!==-1&&live[i+1]===b);
   if(p.dataset.on==='true')edges.append(p)
  }
  explain(live[2]);redraw()
 }
 const prompts={
  PIN_MISMATCH:'实测接口引脚与绑定表不符，先核对网表和针序。',
  OPEN_PATH:'存在不能互达的端点，需核实断点。',
  MULTIPORT_SIGNAL:'点对点信号跨越多个连接器，需复核接线意图。',
  SPLIT_DIFFERENTIAL:'差分线出现跨接口分支。',
  PAD_CHAIN:'一个接口依赖另一个接口的焊盘区域。',
  UNUSED_COPPER:'预留空脚上发现铜连接。',
  BELOW_MIN:'存在低于项目下限的线段。',ABOVE_LIMIT:'超过该网指定的线宽上限。',
  INCOMPLETE:'证据不全，不能判定通过。',NO_ROOT:'需要补充审查参照点。',
  NO_WIDTH_DATA:'缺少同网线宽依据。',NO_TRACK:'未检测到线段，需核对铺铜与焊盘连接。',
  POWER_CHECK:'核算载流、压降、温升和回流，再决定各支路线宽。',
  RETURN_CHECK:'地网需保留连续回流路径，检查跨分割和公共阻抗。',
  TIMING_CHECK:'需按信号类型复核边沿、时序、耦合与参考面。',
  BUS_CHECK:'复核共享总线的负载和支路长度。',LOOP_CHECK:'检查开关电流环路、寄生参数和噪声耦合。',
  PAIR_CHECK:'需核对成对走线、阻抗、偏斜及参考面。'
 };
 const faultLabels={clearance:'铜间距',via_dangling:'悬空过孔',track_dangling:'悬空线段',
  hole_clearance:'孔到铜间距',copper_edge_clearance:'铜到板边间距',annular_width:'环宽',courtyards_overlap:'庭院重叠'};
 const faults=list=>joined(list.map(q=>faultLabels[q]||q));
 function reason(code){
  if(code==='DRC_FAULT')return '严格 DRC 命中'+faults(f.faults)+'。';
  if(code==='OVER_REFERENCE')return '峰值超过原版同网的 '+fixed(f.ref_max)+'，需复核选宽依据。';
  if(code==='COMMON_COPPER'||code==='SHARED_LEG')return '以下铜件分别断开时会同时隔开多个接口，涉及 '+joined(f.shared.map(x=>x.item))+'。';
  if(code==='PLANE_DEPENDENCY')return '依赖整片铺铜 '+joined(f.planes)+'。';
  return prompts[code]||code
 }
 function electrical(){
  const checks=d.reasons.filter(k=>k.endsWith('_CHECK')).map(reason).join('');
  return checks||(f.rule==='open'?'保持空脚，无需引出走线。':'没有触发额外的电气专项。此结果不覆盖串扰和负载实测。')
 }
 function topology(){
  const pads=d.tests.map(t=>'去掉 '+t.via+' 的焊盘区域后，'+(t.lost.length?joined(t.lost)+' 不可达':row.ports.filter(k=>k!==t.via).join('、')+' 仍可达')+'。').join('');
  return pads+'逐件检查 '+Object.keys(d.isolation).length+' 个对象，发现 '+f.shared.length+' 个共用线段或过孔，'+f.planes.length+' 处整片铺铜依赖。'
 }
 function explain(name){
  for(const [k,b] of Object.entries(buttons))b.setAttribute('aria-pressed',String(k===name));
  const nameMap={
   input:'核对板文件、工程规则、严格 DRC 和铜形快照。板文件 SHA-256 前 12 位为 '+data[side].board.slice(0,12)+'。',
   terminals:'与接口表一致的引脚为 '+pad(f.pins)+'。'+(f.root.length?'参照 '+joined(f.root)+'。':'')+
        (f.reach?'本网络端点可达。':'有端点断开。')+(d.drc.length?'本网络关联 DRC 类别含'+faults(d.drc)+'。':''),
   topology:live.includes('topology')?topology():'多个连接器共用同一网络时，测试焊盘串接、单一共用段和整片铺铜依赖。',
   plane:'按整面回流审查。多接口共地属于预期连接，不要求地网拆成独立细线。',
   internal:'该路径处理板内网络，检查线宽、端点连通和关联的 DRC 项。没有对它套用跨接口分路要求。',
   single:'按位号合并同一连接器上的多个物理引脚。'+(live.includes('single')?'本网络只涉及 '+joined(row.ports)+'。':''),
   open:'规则表指定的预留引脚应独立悬空，不应通过走线接入其他端点。',
   width:'项目下限 '+f.min_mm+' mm，同网原版峰值 '+fixed(f.ref_max)+'。'+
     (f.limit_mm?'该网硬上限 '+fixed(f.limit_mm)+'。':'未指定强制最大值。')+(d.reasons.includes('OVER_REFERENCE')?reason('OVER_REFERENCE'):''),
   electrical:electrical(),
   invalid:'缺字段、单位不符或输入矛盾时停止。源文件与回执不匹配时，在图运行前拒绝导入。',
   block:'阻断独立分路要求、断线、指定 DRC 故障或硬性线宽越界均会拦截。',
   review:'缺少电气验证或超出参考范围时保留人工复核。',
   accept:'本次检查范围内没有触发分路、线宽与关联故障条件。不能据此投板。'
  };
  const chosen=live.includes(name),last=live.at(-1);
  const body=chosen&&name===last&&d.reasons.length?d.reasons.map(reason).join(''):nameMap[name];
  $('pgExplanation').replaceChildren(strong(layout[name][0]+(chosen?'':' · 未执行')),el('span','',body))
 }

 function jumpObject(key){
  const track=d.items.find(v=>v.key===key);
  const pos=track?[track.layer,(track.a[0]+track.b[0])/2,(track.a[1]+track.b[1])/2]:d.markers?.[key];
  if(!pos){showAt(row.id);return}
  const [layer,x,y]=pos;
  S.overlay=false;
  for(const k of ['turns','gapView','metal','labels','showPair'])$(k).checked=['metal','labels','showPair'].includes(k);
  locate(x,y,row.id,layer,titles[side]+' · '+row.name+' · L'+layer+' '+key+
    (track?' · '+fixed(track.w):' · '+titleKey(key)),key.startsWith('f')?4:14)
 }
 function detail(){
  const key=$('pgTest').value,s=$('pgSim');
  s.replaceChildren();s.dataset.remaining='';
  if(!key)return;
  const test=sources[side][String(row.id)].cases[clean(key)];
  const lost=f.pins.filter(x=>!test.outlets.includes(x));
  s.dataset.remaining=test.outlets.join('|');
  s.append(el('span',lost.length?'pgOff':'','与参照点断开　'+pad(lost)),
           el('span',test.outlets.length?'pgOn':'','仍连通　'+pad(test.outlets)));
  eq('pgProbeInfo','KiCad 内存副本 · 移除'+titleKey(key)+' '+key+' 后，整板未连接数由 0 变为 '+test.missing_links+'。'+
    (key.startsWith('f')?'本次移除整片已填充铜，不等同于断开一条线。':d.bored.includes(key)?'该线段落在钻孔内，没有单独剩余铜。':'仅检查到 '+joined(f.root)+' 的连通性。'))
 }
 function probes(){
  const keys=Object.keys(d.isolation);
  const menu=$('pgTest');menu.replaceChildren();
  $('pgProbe').hidden=!keys.length;
  if(keys.length){
   const rank=k=>f.shared.some(z=>z.item===k)?0:f.planes.includes(k)?1:d.isolation[k].length<f.pins.length?2:3;
   const order=(a,b)=>rank(a)-rank(b)||a.localeCompare(b,'en',{numeric:true});
   for(const k of keys.sort(order)){
    const x=d.items.find(t=>t.key===k);
    const m=x?'L'+x.layer+' · '+fixed(x.w):k.startsWith('f')?'L'+d.markers[k][0]:'贯通';
    menu.add(new Option(titleKey(k)+' '+k+' · '+m,k))
   }
  }
  detail()
 }
 function length(t){return Math.hypot(t.a[0]-t.b[0],t.a[1]-t.b[1])}
 function traceInfo(){
  const t=d.items.find(z=>z.key===$('pgTrace').value);
  eq('pgTrackInfo',t?'L'+t.layer+' · '+fixed(t.w)+' 宽，'+length(t).toFixed(4)+' mm 长。起点 ('+t.a.join(', ')+')，终点 ('+t.b.join(', ')+')，单位 mm。':
    f.rule==='open'?'按接口表悬空，无走线。':'未发现走线段。');
  eq('pgTrackNote',t?'本网络共 '+d.items.length+' 段，其中 '+d.wide+' 段宽于 '+fixed(data.baseline)+'，合计 '+d.wide_length.toFixed(3)+' mm。'+
     (d.bored.includes(t.key)?'选中段位于钻孔内。':'按宽度从大到小排列。'):'本网络不计入宽线段数。')
 }
 function tracks(){
  const menu=$('pgTrace'),frag=document.createDocumentFragment();
  for(const t of [...d.items].sort((u,v)=>v.w-u.w)){
   frag.append(new Option(t.key+' · L'+t.layer+' · '+fixed(t.w),t.key))
  }
  menu.replaceChildren(frag);
  menu.closest('.pgLine').hidden=$('pgPeak').hidden=!d.items.length;
  traceInfo()
 }
 function describe(){
  const broken=f.cuts.length?f.cuts:d.tests.filter(t=>t.lost.length);
  if(broken.length)return broken.map(t=>'移除 '+t.via+' 的同网焊盘区域后，'+joined(t.lost)+' 与参照点断开。').join('')+
    d.reasons.filter(k=>k!=='PAD_CHAIN').map(reason).join('');
  if(f.shared.length){
   const key=f.shared[0].item,t=d.items.find(z=>z.key===key);
   return (t?'L'+t.layer+' 的 '+key+' 宽 '+fixed(t.w)+'，长 '+length(t).toFixed(4)+' mm。':titleKey(key)+' '+key+' 是共用连接。')+
    '单独移除后，'+joined(f.shared[0].lost)+' 都与参照点断开。'+
    (f.shared.length>1?'另有 '+(f.shared.length-1)+' 个共用对象。':'')+(f.planes.length?'还依赖整片铺铜。':'')+
    (f.faults.length?reason('DRC_FAULT'):'')+'分路要求未满足。'
  }
  if(f.planes.length)return '未发现单条共用线段或过孔。移除 L'+d.markers[f.planes[0]][0]+' 的整片铺铜 '+f.planes[0]+' 后，两处接口与 '+joined(f.root)+' 同时断开。';
  if(d.tests.length)return '两个接口互不依赖对方的焊盘区域，未发现能同时切断两个接口的单一线段或过孔。'+electrical();
  if(d.reasons.length)return d.reasons.map(reason).join('');
  if(f.rule==='open')return '接口表标为预留空脚，未发现引出线。';
  return (row.ports.length?'仅涉及一个连接器，未发现跨接口共线。':'板内网络，未触发跨接口检查。')+'线宽在本次筛查范围内。'
 }
 function advice(){
  const tips=[];
  if(f.cuts.length||d.tests.some(t=>t.lost.length))tips.push('让各分支从核准的连接点分别引出，不能把另一个接口的焊盘当作必经通道。');
  if(f.faults.length)tips.push('先定位并复核'+faults(f.faults)+'。');
  if(f.shared.length)tips.push('若要消除共同断点，先确认 '+joined(f.root)+' 附近允许的汇接点，再使两个接口分别从该点引出独立分支。只把共用段改细仍会同时断开。');
  if(f.planes.length)tips.push('先核对铜面收窄处、回流路径和过孔冗余，不人为切开整片供电铜。');
  if(f.role==='supply')tips.push('按各支路电流、允许压降、铜厚和温升选宽。'+(row.ports.length>1?'若要求故障隔离，还要核查反灌和限流。':''));
  else if(f.role==='return')tips.push('沿信号回路看参考面有无割裂，检查连接器附近的地过孔和回流绕行。');
  else if(f.role==='differential')tips.push('以差分对为单位检查两线间距、参考面连续性和等长，不把同一插座的翻转引脚当成两个接口。');
  else if(f.role==='switch')tips.push('核对开关电流环路面积、敏感网络间距和寄生效应，保留必要载流铜宽。');
  else if(f.role==='controlled')tips.push('按接口约束核对叠层、参考面与走线间距。时序网络还需核对偏斜和总延时。');
  else if(f.rule==='open')tips.push('对照接口针序表保持预留脚悬空，不额外引线。');
  else if(d.reasons.includes('NO_TRACK'))tips.push('先按原理图确认是否只需单焊盘，或依靠铺铜连通。');
  else tips.push('按原理图保留预期端点。需要独立信号时，不借道其他接口焊盘，线宽和间距应满足叠层及工艺要求。');
  $('pgAdvice').replaceChildren(strong('复核建议'),el('span','',tips.join('')))
 }
 function update(){
  row=views.get(+pins.value);d=row[side];f=d.facts;
  eq('pgStatus',statuses[d.decision]);$('pgStatus').dataset.status=d.decision;
  eq('pgName',row.name);eq('pgRole',roles[f.role]+' · '+plans[f.rule]);
  eq('pgCause',describe());
  eq('pgPorts',(row.ports.length?'接口引脚 '+joined(f.pins):'未连接 J1 至 J6')+(f.root.length?'　·　参照点 '+joined(f.root):''));
  $('pgStats').replaceChildren(...[side,side==='current'?'original':'current'].map(k=>
   el('span','',titles[k]+'　'+(row[k].peak==null?'无线段':'最宽 '+fixed(row[k].peak))+'　'+statuses[row[k].decision])));
  pick=f.shared[0]?.item||f.planes[0]||null;
  eq('pgPin',!pick?'板图看全网':pick.startsWith('t')?'定位共用段':'定位'+titleKey(pick));
  for(const [id,b] of quick)b.setAttribute('aria-pressed',String(id===row.id&&side==='current'));
  $('pgLocal').hidden=row.id!==107;
  tracks();probes();highlight();advice()
 }
 function list(id){
  const view=group.value;
  const filtered=rows.filter(n=>view==='all'||(view==='external'?n.ports.length:
     view==='wide'?n.current.wide:view==='multi'?n.ports.length>1:
     view==='issues'?n.ports.length&&n[side].decision!=='PASS':n.ports.includes(view)));
  const frag=document.createDocumentFragment();
  for(const r of filtered)frag.append(new Option(r.name+' · '+statuses[r[side].decision],String(r.id)));
  pins.replaceChildren(frag);
  if(filtered.some(n=>n.id===id))pins.value=String(id);
  update()
 }
 function choose(k,id,scope){
  side=k;
  $('pgBlind').setAttribute('aria-pressed',String(side==='current'));
  $('pgOrig').setAttribute('aria-pressed',String(side==='original'));
  if(scope)group.value=scope;
  else if(group.value==='issues'&&views.get(id)[side].decision==='PASS')group.value='external';
  tally();list(id)
 }
 const groups=[['external','全部接口网络'],['issues','接口拦截与复核'],['multi','跨接口网络'],['wide','盲测稿宽线网络'],
   ...[...new Set(rows.flatMap(r=>r.ports))].sort().map(k=>[k,k+' 接口']),['all','整板全部网络']];
 for(const [value,label] of groups)group.add(new Option(label,value));
 const quickView=$('pgQuick');
 quickView.append(strong('盲测稿 · 5 个接口宽线网络'));
 for(const r of rows.filter(n=>n.ports.length&&n.current.wide).sort((a,b)=>b.current.wide-a.current.wide)){
  const b=button(r.name,()=>choose('current',r.id,'external'));
  b.append(el('small','',r.current.wide+' 段'));quick.set(r.id,b);quickView.append(b)
 }
 const maxRow=rows.find(r=>r.current.peak===counts.worst);
 quickView.append(button('全板最宽 '+fixed(counts.worst),()=>choose('current',maxRow.id,'wide')));
 group.onchange=()=>list(row.id);pins.onchange=update;
 $('pgBlind').onclick=()=>choose('current',row.id);
 $('pgOrig').onclick=()=>choose('original',row.id);
 $('pgPin').onclick=()=>pick?jumpObject(pick):showAt(row.id);
 $('pgPeak').onclick=()=>jumpObject(d.items.find(t=>t.w===d.peak).key);
 $('pgTest').onchange=detail;$('pgFind').onclick=()=>jumpObject($('pgTest').value);
 $('pgTrace').onchange=traceInfo;$('pgLocate').onclick=()=>jumpObject($('pgTrace').value);
 function focusBAT(which,k){
  choose(which,107,'external');
  $('pgTrace').value=k;traceInfo();jumpObject(k)
 }
 $('pgThrough').onclick=()=>focusBAT('current','t2308');
 $('pgEscape').onclick=()=>focusBAT('original','t5687');
 $('pgReset').onclick=()=>choose('current',107,'external');
 choose('current',107,'external')
})();
