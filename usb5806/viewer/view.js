'use strict';
const by=id=>document.getElementById(id), map=by('map'), ctx=map.getContext('2d');
const board={mode:'routes',port:0,kind:'TX',layer:0,issue:0,model:0,zoom:1,x:146,y:102,pin:0};
const names=['UP','P1','P2','P3','P4','P5','P6'];
const layerNames=['F.Cu','In1.Cu','In2.Cu','In3.Cu','In4.Cu','B.Cu'];
const layerText=['顶层信号 · SS 及引出','地平面 · 顶层回流','1.2 V · 核心供电','3.3 V 与端口 5 V','地平面 · 底层回流','底层信号 · D± 和控制'];
const colors={TX:'#ffac64',RX:'#57e5bf',D:'#aebdff',GND:'#49837b',VDD12:'#8b77c6',VDD33:'#db884c',PORT5V:'#a79045'};
const typeOf=n=>n.split('_')[1];
const current=()=>names[board.port]+'_'+board.kind;
const gap=()=>HUB.gaps[board.issue];
const pair=n=>HUB.channels.find(c=>c.name===n);
const pairs={};
for(const c of HUB.channels){
  for(const w of c.lanes){
    pairs[w.net]=c.name;
    if(w.cap)pairs[w.net.replace('_TX_','_TX_IC_')]=c.name;
  }
}
const bodies=Object.fromEntries(HUB.bodies.map(x=>[x[0],x]));
const layers={};
for(const [name,values] of Object.entries(HUB.planes))layers[name]=values.map(([net,path])=>[net,new Path2D(path)]);
const ends=[[130,41],[86,86],[86,118],[115,163],[146,163],[177,163],[162,41]];
const fmt=(n,d=2)=>Number(n).toFixed(d);
const esc=s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const link=(url,s,cls='')=>'<a class="'+cls+'" href="'+esc(url)+'" rel="noopener" target="_blank">'+esc(s)+' ↗</a>';
function buttons(items,choice,k){return items.map((s,i)=>'<button data-'+k+'="'+i+'" aria-pressed="'+(choice===i)+'">'+s+'</button>').join('')}
function dot(x,y,r,color){ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fillStyle=color;ctx.fill()}
function line(x,y,u,v,w,color){ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.strokeStyle=color;ctx.lineWidth=w;ctx.stroke()}
function pill(x,y,w,h,fill,stroke,r=.4,l=.08){
  ctx.beginPath();ctx.roundRect(x-w/2,y-h/2,w,h,r);
  if(fill){ctx.fillStyle=fill;ctx.fill()}
  if(stroke){ctx.strokeStyle=stroke;ctx.lineWidth=l;ctx.stroke()}
}
function label(x,y,text,size,color){
  ctx.fillStyle=color;ctx.font='600 '+size+'px "Liberation Mono", monospace';ctx.textAlign='center';ctx.textBaseline='middle';ctx.fillText(text,x,y);
}
function via(x,y,w,h,c){
  if(w===h)dot(x,y,w/2,c);else pill(x,y,w,h,c,null,Math.min(w,h)/2);
}
function netState(n){
  let p=pairs[n];
  if(board.mode==='gaps')return p===gap().pair?1:(p||n)===gap().other?2:0;
  if(board.mode==='layers')return p?1:0;
  return p===current()?1:p&&p.split('_')[0]===names[board.port]?2:0;
}
let unit=1,midX=0,midY=0;
function draw(){
  if(board.mode==='model')return;
  const rect=map.getBoundingClientRect(),w=rect.width,h=rect.height,ratio=Math.min(3,devicePixelRatio||1);
  map.width=Math.round(w*ratio);map.height=Math.round(h*ratio);
  unit=Math.min((w-24)/133,(h-57)/135)*board.zoom;
  midX=w/2;midY=h/2+12;
  const dx=midX-board.x*unit,dy=midY-board.y*unit;
  ctx.setTransform(unit*ratio,0,0,unit*ratio,dx*ratio,dy*ratio);
  ctx.lineJoin='round';ctx.lineCap='round';
  const g=board.mode==='gaps',l=board.mode==='layers',layer=g?gap().layer:l?layerNames[board.layer]:'';
  const plane=layer&&layers[layer],b=board.zoom,px=1/unit;
  pill(146,102,128,130,'#123733','#6a9b85',0,1.15*px);
  if(plane){
    for(const [name,path] of plane){ctx.fillStyle=colors[name];ctx.fill(path,'evenodd')}
  }
  if(!plane){
    for(const [ref,x,y,a,side,x1,y1,x2,y2] of HUB.bodies){
      if(layer&&layer!==side)continue;
      ctx.save();ctx.translate(x,y);ctx.rotate(-a*Math.PI/180);
      let socket=ref.startsWith('J');
      pill((x1+x2)/2,(y1+y2)/2,x2-x1,y2-y1,socket?'#284948':'#0d2a2b99',
           socket?'#749e91':'#45645c',.12,Math.min(.2,px));
      if(socket&&Number(ref.slice(1))<=7)line(x1+.8,y2-1,x2-.8,y2-1,.45,'#7baba1');
      ctx.restore();
    }
    for(let order of [0,2,1]){
      for(const [net,side,width,x,y,a,c] of HUB.tracks){
        if((layer&&layer!==side)||netState(net)!==order)continue;
        const p=pairs[net],col=p?colors[typeOf(p)]:null;
        const st=order===1?g?'#79f3da':col:order===2?g?'#ff9365':col+'bc':col?col+'59':net==='GND'?'#466a62':'#678881';
        if(order===1&&!l&&b<2.5)line(x,y,a,c,Math.max(width,5*px),st+'18');
        line(x,y,a,c,Math.max(width,px*(order===1&&!l?1.75:order?1.20:1)),st);
      }
    }
  }
  for(const [net,d,drill,x,y] of HUB.vias){
    let active=netState(net);
    dot(x,y,d/2,active?'#e2bd73':net==='GND'?'#7d9980':'#b8935b');dot(x,y,drill/2,'#0c2225');
  }
  for(const [ref,n,net,side,x,y,a,c,dx,dy] of HUB.pads){
    if(layer&&layer!==side&&!dx)continue;
    const st=netState(net),col=st?(g&&st===2?'#ff9866':'#ffe1a0'):ref==='U1'&&n==='101'?'#bb935f':ref[0]==='J'?'#c6b17c':'#9a9b79';
    if(dx){via(x,y,a,c,col);via(x,y,dx,dy,'#0c2423')}
    else pill(x,y,a,c,col,null,.025);
    if(!(g||plane)&&st===1&&b>=2.8&&ref[0]==='U'){
      const [cx,cy]=bodies[ref].slice(1,3),sx=x-cx,sy=y-cy;
      label(x+(Math.abs(sx)>Math.abs(sy)?-Math.sign(sx)*1.04:0),y+(Math.abs(sx)>Math.abs(sy)?0:-Math.sign(sy)*1.04),n,Math.min(.31,Math.max(.2,10*px)),'#fef9db');
    }
  }
  if(!layer&&b<3.4){
    let sz=Math.max(1.4,11*px);
    pill(146,102,sz*3.65,sz*1.8,'#16312b',null,.42);
    label(146,102,'U1',sz,'#d7ede3');
    for(const [i,[x,y]] of ends.entries()){
      let selected=i===board.port;
      let w=sz*2.7,h=sz*1.7;
      pill(x,y,w,h,selected?'#d6f6e1':'#14312f',selected?'#d6f6e1':'#75aa99',.9,.7*px);
      label(x,y,names[i],sz,selected?'#15392c':'#dcf0e9');
    }
    for(let i=8;i<=9;i++){
      const [r,x,y]=bodies['J'+i];
      label(x+7,y,r,Math.max(1.55,10*px),'#c7dacf');
    }
    if(b<1.4){
      label(187.5,65,'USB5806',Math.max(2.7,14*px),'#d6eee0');
      label(187.5,70,'2S4P / REV A',Math.max(1.9,10*px),'#94b9a9');
      if(w>500)label(191,135,'J8  PORTS',Math.max(1.9,10*px),'#94b9a9');
      if(w>500)label(191,140,'J9  LOGIC',Math.max(1.9,10*px),'#94b9a9');
    }
  }
  if(g){
    ctx.setLineDash([5*px,5*px]);ctx.strokeStyle='#b6d7c18f';ctx.lineWidth=px;ctx.strokeRect(136.6,92.6,18.8,18.8);ctx.setLineDash([]);
    if(board.zoom<2.5)for(let t of HUB.gaps.filter(t=>t.layer===layer))dot(t.at[0],t.at[1],2.4*px,'#ff906a9a');
    mark(...gap().at);
  }
  if(board.pin){
    const p=HUB.pads.find(p=>p[0]==='U1'&&+p[1]===board.pin);
    mark(p[4],p[5]);
  }
  function mark(x,y){
    ctx.beginPath();ctx.arc(x,y,12.5*px,0,Math.PI*2);ctx.strokeStyle='#ffed7b';ctx.lineWidth=2*px;ctx.stroke();
    for(let sign of [-1,1]){
      line(x+sign*17*px,y,x+sign*23*px,y,1.5*px,'#ffed7b');
      line(x,y+sign*17*px,x,y+sign*23*px,1.5*px,'#ffed7b');
    }
  }
  const ruler=[.2,.5,1,2,5,10,20,50].find(n=>n*unit>=39)||50,
        x=board.x-((w/2-14)*px),y=board.y+((h/2-27)*px);
  line(x,y,x+ruler,y,1.2*px,'#ecf8ef');
  for(const c of [0,ruler])line(x+c,y-2*px,x+c,y+2*px,px,'#ecf8ef');
  label(x+ruler+27*px,y,String(ruler)+' mm',11*px,'#e3f4ec');
  by('status').textContent=(g?gap().layer:l?layer:'XY')+'  /  '+b.toFixed(1)+'×'+(board.pin?'  U1.'+board.pin:'');
}
function fit(){board.x=146;board.y=102;board.zoom=1;board.pin=0}
function clamp(){
 board.zoom=Math.min(36,Math.max(1,board.zoom));
 board.x=Math.max(82,Math.min(210,board.x));board.y=Math.max(37,Math.min(167,board.y));
 if(board.zoom===1){board.x=146;board.y=102}
}
function zoom(factor,u=0,v=0){
 const before=board.zoom;board.zoom=Math.min(36,Math.max(1,board.zoom*factor));
 board.x+=u/unit*(1-before/board.zoom);board.y+=v/unit*(1-before/board.zoom);clamp();draw();
}
function review(index){
  board.mode='gaps';board.issue=(index+HUB.gaps.length)%HUB.gaps.length;
  [board.x,board.y]=gap().at;board.zoom=12;board.pin=0;render();
}
function pinInfo(locate=false){
 const n=Number(by('pin').value),p=HUB.pins[n-1];
 if(!p||!Number.isInteger(n)){by('pininfo').textContent='请输入 1 至 101 的整数。';return}
 by('pininfo').textContent='U1.'+n+'　'+p.Function.replace(' (local number)','')+'　→　'+p['PCB at IC']+(p.Socket?'　→　'+p.Socket+'.'+p['Socket pin']+' '+p['Socket function']:'')+(n===101?'　库内裸露焊盘编号':'');
 if(!locate)return;
 const channel=HUB.channels.find(c=>c.lanes.some(w=>w.pin===n));
 if(channel){board.port=names.indexOf(channel.name.split('_')[0]);board.kind=typeOf(channel.name)}
 const pad=HUB.pads.find(p=>p[0]==='U1'&&+p[1]===n);
 board.mode='routes';board.pin=n;board.zoom=n===101?8:19;board.x=pad[4];board.y=pad[5];render();
}
function legend(list,hint){
 return list.map(([c,s])=>'<span><i style="background:'+c+'"></i>'+s+'</span>').join('')+'<span class="hint">'+hint+'</span>';
}
function routes(){
 let c=pair(current()),a=c.lanes[0],b=c.lanes[1],port=board.port;
 let table=c.lanes.map((v,k)=>{
  let p=HUB.pins[v.pin-1];
  return '<tr><td>'+['+','−'][k]+'</td><td>'+v.pin+'</td><td>'+v.socket+' · '+p['Socket function']+'</td><td>'+v.clamp+'</td><td>'+fmt(v.copper_mm,3)+'</td></tr>'
 }).join('');
 let note=port?'PRT_CTL'+port+' 经 U1.'+[0,70,62,58,57,52,51][port]+' 连接 U'+(port+1)+' 的 EN 和 FAULT_N。口端稳态估算 '+fmt(HUB.power[port-1].at_pad_V,3)+' V。':
    'J1 仅检测上游 VBUS。两对 SS 分别翻转对内极性，收发方向不变。D+ 和 D− 保持标准针序。';
 let detail=board.kind==='D'?'每线换层 1 次，最近回流孔中心距最大 '+fmt(Math.max(a.return_mm,b.return_mm))+' mm。':
     board.kind==='TX'?a.cap+' 和 '+b.cap+' 各串联 100 nF，均在顶层。':'RX 两线直达芯片，均在顶层，隔直电容在对端发送侧。';
 by('panel').innerHTML='<h3>'+(port?'下行端口 '+port:'上行主机口')+'　<small>'+c.connector+' / TYPE '+(port?'A':'B')+'</small></h3>'+
  '<div class="ports">'+buttons(names,port,'port')+'</div><div class="taps">'+buttons(['SS · TX','SS · RX','USB 2.0'],['TX','RX','D'].indexOf(board.kind),'pair')+'</div>'+
  '<div class="pairData"><div class="line"><b>'+c.name+'</b><span class="tag">'+(a.vias?'L1 → L6':'L1')+'</span></div>'+
  '<table><thead><tr><th>极性</th><th>U1</th><th>'+c.connector+' 接脚</th><th>TVS</th><th>铜长 mm</th></tr></thead><tbody>'+table+'</tbody></table></div>'+
  '<div class="mini">对内差 <b>'+(c.skew_mm<.001?'&lt; 0.001':fmt(c.skew_mm,3))+' mm</b>　·　参考上限 '+c.limit_mm+' mm</div>'+
  '<div class="inset">'+detail+' 以两根导体的平面铜长计，边距约 0.24 mm 的平行段占 <b>'+fmt(HUB.coverage[c.name],1)+'%</b>。</div><p>'+note+'</p>';
 by('legend').innerHTML=legend([[colors.TX,'TX 发射'],[colors.RX,'RX 接收'],[colors.D,'D±'],['#dcc18c','焊盘']],'点选接口 · 拖动平移 · 滚轮缩放');
}
function render(){
 const mode=board.mode,is3=mode==='model';
 for(const b of by('modes').children)b.setAttribute('aria-pressed',String(b.dataset.mode===mode));
 for(const id of ['map','tools','status'])by(id).hidden=is3;
 by('assembly').hidden=!is3;
 if(mode==='routes')routes();
 if(mode==='layers'){
  let list=layerText.map((t,i)=>'<b>L'+(i+1)+'</b><span>'+t+'</span><i style="background:'+['#cf8a47',colors.GND,colors.VDD12,colors.VDD33,colors.GND,'#6b94be'][i]+'"></i>');
  by('panel').innerHTML='<h3>2S4P　<small>6 层 · 1.20 mm</small></h3><div class="options">'+buttons(list,board.layer,'layer')+'</div><p>点击层名切换。所有铜层保持从顶面观察，内层按 KiCad 回读的填充轮廓显示。外侧介质各 0.10 mm，铜厚各 35 µm。</p><div class="inset">L4 分区供电。高速走线参考相邻 L2 或 L5 地平面，不能跨过回流缺口。</div>';
  by('legend').innerHTML=legend([[colors.GND,'地'],[colors.VDD12,'1.2 V'],[colors.VDD33,'3.3 V'],[colors.PORT5V,'5 V']],'顶面观察 · 孔和焊盘为投影');
 }
 if(mode==='gaps'){
  let t=gap();
  const inside=Math.max(Math.abs(t.at[0]-146),Math.abs(t.at[1]-102))<=9.4;
  by('panel').innerHTML='<h3>间距提示　<small>'+(board.issue+1)+' / '+HUB.gaps.length+'</small></h3><p>按受检线对与邻线分组，含地线及反向记录。点击“全板”查看分布。</p>'+
   '<select id="issue" aria-label="间距提示位置">'+HUB.gaps.map((x,i)=>'<option value="'+i+'" '+(i===board.issue?'selected':'')+'>'+(i+1)+'　'+x.pair+' / '+esc(x.other)+'　'+fmt(x.gap_mm,3)+' mm</option>').join('')+'</select>'+
   '<div class="gapButtons"><button id="prev">上一个</button><button id="next">下一个</button><button id="center">定位</button></div>'+
   '<div class="inset">'+t.layer+'　'+t.pair+' 与 '+esc(t.other)+'<br>最小边距 <b>'+fmt(t.gap_mm,3)+' mm</b>　目标 '+fmt(t.target_mm,2)+' mm<br>两线合计靠近 '+fmt(t.near_mm,2)+' mm，其中平行 '+fmt(t.parallel_mm,2)+' mm<br>检测点 ('+t.at.map(n=>fmt(n,3)).join(', ')+') mm · '+(inside?'芯片扇出区':'扇出区外')+'</div>'+
   '<div class="reason">按 AN26.2 的 3X / 5X 检查走线。平行长度不含圆端，不能换算串扰。虚线框仅供定位。 <a href="output/spacing-review.csv" download>导出复核表 ↓</a></div>';
  by('issue').onchange=e=>review(+e.target.value);by('prev').onclick=()=>review(board.issue-1);by('next').onclick=()=>review(board.issue+1);by('center').onclick=()=>review(board.issue);
  by('legend').innerHTML=legend([['#79f3da','受检线对'],['#ff9365','相邻走线'],['#ffed7b','最近点']],'按铜边间距排序');
 }
 if(is3){
  by('assembly').src='output/'+['assembly.jpg','top.png','bottom.png'][board.model];
  by('panel').innerHTML='<h3>装配核对　<small>FreeCAD 1.1.4</small></h3><div class="taps">'+buttons(['斜视','正面','背面'],board.model,'model')+'</div>'+
  '<table><tbody><tr><th>自建模型</th><td>14 类 / 152 件</td></tr><tr><th>有效实体</th><td>787</td></tr><tr><th>核对焊尾</th><td>101</td></tr><tr><th>模型交叠</th><td>0</td></tr><tr><th>包络 mm</th><td>129.25 × 133.26 × 16.11</td></tr></tbody></table>'+
  '<div class="reason">代理模型不含实际弹片、插头和公差。Type-A 焊尾相对名义板底约 −0.25 至 +0.05 mm，装配前须确认。</div><div class="m3d">'+link('output/USB5806_Lab.step','STEP 装配','file')+link('output/harness.svg','线束图','file')+'</div>';
  by('legend').innerHTML='<span>KiCad 9.0.9 渲染　·　使用本地近似模型</span>';
 }
 draw();
}
by('modes').onclick=e=>{
 let el=e.target.closest('[data-mode]');if(!el)return;
 fit();board.mode=el.dataset.mode;
 if(board.mode==='gaps')review(board.issue);else render();
};
by('panel').addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 let d=b.dataset;
 if('port' in d)board.port=+d.port;
 else if('pair' in d)board.kind=['TX','RX','D'][+d.pair];
 else if('layer' in d)board.layer=+d.layer;
 else if('model' in d)board.model=+d.model;
 else return;
 if(!('layer' in d))fit();render();
 if(board.mode==='routes'){by('pin').value=pair(current()).lanes[0].pin;pinInfo()}
});
by('locate').onclick=()=>pinInfo(true);
by('pin').onkeydown=e=>{if(e.key==='Enter')pinInfo(true)};
by('pin').oninput=()=>pinInfo();
by('plus').onclick=()=>zoom(1.7);by('minus').onclick=()=>zoom(1/1.7);by('fit').onclick=()=>{fit();draw()};
map.addEventListener('wheel',e=>{
 if(!e.ctrlKey&&!e.shiftKey&&board.zoom<=1&&e.deltaY>=0)return;
 e.preventDefault();let d=e.deltaY||e.deltaX;zoom(d>0?.8:1.25,e.offsetX-midX,e.offsetY-midY);
},{passive:false});
let drag;
map.onpointerdown=e=>{map.setPointerCapture(e.pointerId);drag=[e.clientX,e.clientY,board.x,board.y]};
map.onpointermove=e=>{
 if(!drag||board.zoom===1)return;
 board.x=drag[2]-(e.clientX-drag[0])/unit;board.y=drag[3]-(e.clientY-drag[1])/unit;clamp();draw();
};
map.onpointercancel=()=>drag=null;
map.onpointerup=e=>{
 if(!drag)return;
 if(Math.hypot(e.clientX-drag[0],e.clientY-drag[1])<6&&board.mode==='routes'){
  let x=board.x+(e.offsetX-midX)/unit,y=board.y+(e.offsetY-midY)/unit;
  const hit=HUB.pads.find(([r,n,net,l,c,d,w,h])=>r==='U1'&&n&&Math.abs(x-c)<=w/2&&Math.abs(y-d)<=h/2);
  if(hit){by('pin').value=hit[1];pinInfo(true)}
  else {
   for(let i=0;i<7;i++){
    let [,u,v]=bodies['J'+(i+1)];
    if(Math.hypot(x-u,y-v)<9||Math.hypot(x-ends[i][0],y-ends[i][1])<7){
     board.port=i;fit();render();by('pin').value=pair(current()).lanes[0].pin;pinInfo();break;
    }
   }
  }
 }
 drag=null;
};
function tolerance(){
 const bias=Number(by('tol').value),r=HUB.rail.VDD12,low=r.low_with_drop_V+1.2*(.01-bias/100);
 const threshold=r.release_max_screen_V,diff=1000*(low-threshold);
 by('tolValue').textContent=bias.toFixed(1)+'%';
 by('vlow').textContent=fmt(low,4)+' V';by('vtrip').textContent=fmt(threshold,4)+' V';
 by('margin').textContent=(diff>=0?'+':'')+fmt(diff,1)+' mV';
 by('reading').textContent=diff>0?'估值高于监控门限，仍须测量启动与瞬态。':'仍高于芯片 1.08 V 工作下限，监控器却可能无法释放复位。';
 by('reading').className=by('margin').className=diff>0?'positive':'warn';
}
function bars(){
 const rows=HUB.startup.filter(c=>c.port_cap_uF===+by('bulk').value&&c.stress_resistor===by('stress').checked);
 by('barplot').innerHTML=rows.map(c=>'<div class="barrow"><span>'+fmt(c.demand_ms)+' ms</span><div class="track"><i class="'+(c.clipped_ms?'clip':'')+'" style="width:'+Math.min(100,c.peak_A/1.2*100)+'%"></i></div><b>'+fmt(c.peak_A,3)+' A</b></div>').join('')+'<small>'+rows.filter(c=>c.clipped_ms).length+' / 3 组达到模型限流值</small>';
}
const gates=[
 ['版本与脚表','先确认训练对象','本板沿用 USB5806/KD。比对 3 版百脚表和 AN2316 表 277。旧手册在 21、22、24 脚保留的 GPIO 别名后来被删去。','型号、步进或引脚有变动时，回到原厂资料逐项重建映射。',[['data/variants.json','版本差异'],['output/pin-review.csv','逐脚表']]],
 ['隔离重绘','先验证绘制可以重现','LangGraph 在本次运行中选择 Linux。主进程和隔离进程分别重绘，23 个填铜前文件摘要完全一致。','显式要求 Windows 而认证连接失效时会停止。本板没有 Windows 重绘或远端 GPT 接手记录。',[['output/flow.json','运行记录'],['output/workflow.mmd','决策图'],['output/station.json','重绘记录']]],
 ['图板与铜线','验证每一条数据路径','KiCad 原生 ERC、DRC、未连接、图板一致性均为零。独立检查回读了 504 个逻辑针脚与 99 个有效网络，并沿实际铜线和换层过孔追踪 42 根数据线。','参考面有缺口时，先调整引出、过孔或铺铜，再从重新填铜开始复测。',[['output/audit.json','审图数据'],['output/screen.json','孔槽与接口'],['output/drc.json','DRC']]],
 ['电源与信号','用模型缩小实测范围','二维截面模型得到约 90.25 Ω。两种人为压力组合给出约 78 至 103 Ω，显示材料与压合参数十分重要。静态铜面模型中最低端口焊盘估值约 4.907 V。','向板厂索取实际叠层和公差。数字不能代替阻抗条、TDR、眼图或供电台架。',[['output/field.json','阻抗模型'],['output/plane-dc.json','平面压降'],['output/spice.json','启动试算']]],
 ['装配与线束','把几何和电气分开核查','组合件含 152 件器件和 4 个安装孔。另用 WireViz 生成 12 根线的固定线束图，将线号与 KiCad 导出的 J8、J9 网表交叉核对。','有装配冲突应回到原厂尺寸。线长、端子、应力保护和压接工艺仍需实物确认。',[['output/harness.svg','线束图'],['output/mechanical.json','机械复核'],['output/leads.csv','线号表']]],
 ['故障注入','图板一起改错，规则仍可能通过','在临时副本中将三只 200 kΩ 配置电阻同时改成 10 kΩ，原生检查仍为零，独立规则识别出档位不符。另做断线、极性调换、移除地面试验。','再用 35 个回读和几何反例检查漏脚、错料、支线和孔槽。反例被拦下只说明这些故障已覆盖。',[['output/native-controls.json','四份临时工程'],['output/negative.json','35 个反例']]],
 ['工程师复核','学习结束，生产仍待评审','现有证据覆盖资料、EDA 设计、软件检查及有限仿真。没有制造文件、PCB 实物、上电波形或独立工程师签核。','物料、DFM、供电与热、高速链路、EMC、接口兼容性和样机功能仍有待核实。记录表中的 19 项都尚未实测。',[['output/bench-template.csv','首板记录表'],['output/bench.json','模拟故障分流'],['output/bom.csv','BOM']]]
];
function gate(n){
 const g=gates[n];by('gates').innerHTML=buttons(gates.map((row,i)=>'<span>0'+(i+1)+'　'+row[0]+'</span><span>→</span>'),n,'gate');
 by('detail').innerHTML='<h3>'+g[1]+'</h3><p>'+g[2]+'</p><div class="reason">'+g[3]+'</div><div>'+g[4].map(([url,s])=>link(url,s,'file')).join('')+'</div>';
}
by('gates').onclick=e=>{let b=e.target.closest('[data-gate]');if(b)gate(+b.dataset.gate)};
by('tol').oninput=tolerance;by('bulk').onchange=bars;by('stress').onchange=bars;
let count=8;
for(let name of new Set(HUB.cards.map(c=>c.chapter)))by('chapter').add(new Option(name.replace('USB5806 · ',''),name));
function notes(){
 let terms=by('query').value.trim().toLowerCase().split(/\s+/),chapter=by('chapter').value;
 let cards=HUB.cards.filter(c=>(!chapter||chapter===c.chapter)&&terms.every(t=>
 [c.id,c.title,c.chapter,c.tags,c.evidence,c.action,...c.refs.map(r=>r.label)].join(' ').toLowerCase().includes(t)));
 by('count').textContent=cards.length+' / '+HUB.cards.length;
 by('noteslist').innerHTML=cards.slice(0,count).map(c=>'<details id="'+c.id+'"><summary><code>'+c.id+'</code>'+esc(c.title)+'</summary><div class="copy"><p>'+esc(c.evidence)+'</p><p>'+esc(c.action)+'</p>'+c.refs.map(r=>link(r.url,r.label,'cite')).join(' ')+'</div></details>').join('')||'<p class="inset">没有匹配记录。可尝试脚号、网名或清除章节筛选。</p>';
 by('more').hidden=count>=cards.length;
}
by('query').oninput=by('chapter').onchange=()=>{count=8;notes()};
by('more').onclick=()=>{count+=8;notes()};
function anchor(){
 if(!/^#USB\d\d$/.test(location.hash))return;
 by('chapter').value='';by('query').value=location.hash.slice(1);count=8;notes();let d=by(location.hash.slice(1));
 if(d){d.open=true;d.scrollIntoView({block:'center'})}
}
window.addEventListener('hashchange',anchor);
new ResizeObserver(draw).observe(by('stage'));
render();pinInfo();tolerance();bars();gate(0);notes();anchor();
