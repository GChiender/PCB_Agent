// BRD coordinates start at bottom left. Row 27 is only 5 mm high.
const cellName=(layer,x,y)=>'CU-'+layer+'.'+(x+1)+'.'+(y+1);
function tileAt(layer,x,y){
  const h=y===26?5:10;
  const r={kind:'tile',title:'名义残铜率',layer,x,y,h,label:cellName(layer,x,y),
    xy:[x*10+5,y*10+h/2],pct:D.fill.grid[layer][y][x]};
  mode='draw';layerProfiles=true;
  reviewAt(r);
}
function cellDetails(el,r,row){
  const item=D.fill.layers[r.layer];
  row('本格残铜率',r.pct.toFixed(3)+'%');
  row('整层残铜率',item.percent.toFixed(3)+'%');
  row('横向 X',r.x*10+' – '+(r.x*10+10)+' mm');
  row('纵向 Y',r.y*10+' – '+(r.y*10+r.h)+' mm');
  const nav=element('div','drillActions');
  nav.append(jumpActions('cellBelow','上一层',()=>tileAt(r.layer-1,r.x,r.y),r.layer>1),
    jumpActions('cellDialog','残铜分布',()=>openMap(r.layer,r.x,r.y)),
    jumpActions('cellAbove','下一层',()=>tileAt(r.layer+1,r.x,r.y),r.layer<44));
  el.append(nav,element('p','muted','金框标明统计范围。百分比按 R12 名义几何计算，切换显示内容不会改动统计值。'));
  $('fitPair').textContent='重定位';$('focusLayer').textContent='退出定位';
}
function paintCell(r){
  g.save();g.lineWidth=2/s;g.strokeStyle=colors.gold;g.strokeRect(10*r.x,10*r.y,10,r.h);
  textAt(r.xy[0],r.y*10+r.h-16/s,r.label+'   '+r.pct.toFixed(2)+'%',colors.gold,12);
  g.restore();
}
function cellQuery(term){
  const k=/^CU-([1-9][0-9]?)(?:\.([1-9][0-9]?)\.([1-9][0-9]?))?$/.exec(term);
  if(!k||+k[1]>44)return false;
  if(!k[2])openMap(+k[1]);
  else if(+k[2]<=37&&+k[3]<=27)tileAt(+k[1],+k[2]-1,+k[3]-1);
  else return false;
  return true;
}
let openMap;
function installMap(){
  const panel=element('dialog');
  panel.id='densityPanel';panel.setAttribute('aria-labelledby','fillTitle');
  panel.innerHTML='<div class="line"><h2 id="fillTitle">残铜分布 <span>R12 · 名义几何</span></h2><button id="closeMap">关闭</button></div>'+
   '<div class="fillSplit"><section><div class="line" id="fillStats"><h3 id="fillLayer"></h3><b id="fillMean"></b></div>'+
   '<canvas id="heat" tabindex="0" width="1480" height="1060" aria-label="残铜率分布，用方向键选格，回车定位" aria-describedby="cellRead"></canvas>'+
   '<div class="fillLegend">0%<i></i>100%</div><div class="line cellControl"><div><b id="cellKey"></b>'+
   '<div id="cellRead" aria-live="polite"></div></div><button id="useCell">定位到板</button></div>'+
   '<p>点击或用方向键选格。左下为原点，每格 10 × 10 mm，最上排高 5 mm。按板框扣除轮廓槽后的面积计，铜区取并集并扣除名义孔。未模拟背钻扩孔、补铜和蚀刻。</p></section>'+
   '<section><div class="line fillTop"><h3>铜层</h3><span>占板面积</span></div><div id="fillLevels"></div></section></div>';
  document.body.append(panel);
  const heat=$('heat'),ctx=heat.getContext('2d'),levels=$('fillLevels');
  const swatches=['#172331','#23465b','#277579','#42b3a0','#b1f8d5'];
  const rgb=swatches.map(hex=>[1,3,5].map(i=>parseInt(hex.slice(i,i+2),16)));
  function shade(v){
    const i=Math.min(3,Math.floor(v/25)),t=v/25-i;
    return 'rgb('+rgb[i].map((u,j)=>Math.round(u*(1-t)+rgb[i+1][j]*t)).join(',')+')';
  }
  let n=1,x=18,y=13;
  function repaint(){
    ctx.fillStyle='#0e1a21';ctx.fillRect(0,0,1480,1060);
    for(const [j,row] of D.fill.grid[n].entries()){
      for(const [i,value] of row.entries()){
        ctx.fillStyle=shade(value);
        ctx.fillRect(i*40+1,Math.max(0,1020-j*40)+1,38,j===26?18:38);
      }
    }
    ctx.lineWidth=5;ctx.strokeStyle='#ffca69';
    ctx.strokeRect(40*x+2.5,Math.max(0,1020-y*40)+2.5,35,y===26?15:35);
    $('cellKey').textContent=cellName(n,x,y)+'　'+D.fill.grid[n][y][x].toFixed(2)+'%';
    $('cellRead').textContent='X '+10*x+'–'+(10*x+10)+'　Y '+10*y+'–'+Math.min(265,10*y+10)+' mm';
  }
  function pick(level){
    n=level;
    for(const b of levels.children)b.setAttribute('aria-pressed',b.id==='cu'+n);
    $('fillLayer').textContent=L(n)+'  /  '+D.layers[n-1].name.replace(/^L\d+_/,'');
    $('fillMean').textContent=D.fill.layers[n].percent.toFixed(2)+'%';
    repaint();
  }
  for(let i=1;i<=44;i++){
    const v=D.fill.layers[i].percent;
    const b=jumpActions('cu'+i,'',()=>pick(i));
    const track=element('i');
    track.style.setProperty('--bar',v+'%');
    b.append(element('span','',L(i)),track,element('span','',v.toFixed(2)+'%'));
    levels.append(b);
  }
  function point(e){
    const r=heat.getBoundingClientRect();
    const i=Math.max(0,Math.min(36,Math.floor(37*(e.clientX-r.left)/r.width)));
    const j=Math.max(0,Math.min(26,Math.floor(26.5*(r.bottom-e.clientY)/r.height)));
    if(i!==x||j!==y){x=i;y=j;repaint();}
  }
  heat.onclick=point;
  heat.onpointermove=e=>{if(e.pointerType==='mouse'&&e.buttons===1)point(e)};
  const go=()=>{panel.close();tileAt(n,x,y);C.focus({preventScroll:true})};
  $('useCell').onclick=go;
  heat.onkeydown=e=>{
    const move={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,1],ArrowDown:[0,-1],Home:[-37,-27],End:[37,27]};
    if(e.key==='Enter'){e.preventDefault();go();return;}
    if(!Object.hasOwn(move,e.key))return;
    e.preventDefault();
    const [dx,dy]=move[e.key];
    x=Math.min(36,Math.max(0,x+dx));y=Math.min(26,Math.max(0,y+dy));repaint();
  };
  $('closeMap').onclick=()=>panel.close();
  openMap=(layer,i=18,j=13)=>{x=i;y=j;pick(layer);panel.showModal();panel.scrollTop=0;};
  $('inspect').before(jumpActions('density','残铜率',()=>{
    if(finding?.kind==='tile')openMap(z,finding.x,finding.y);
    else openMap(z||selected.z||1,Math.max(0,Math.min(36,Math.floor(cx/10))),Math.max(0,Math.min(26,Math.floor(cy/10))));
  }));
}
