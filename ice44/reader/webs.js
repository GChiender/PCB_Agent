'use strict';
// XY on the main canvas. Horizontal axis here is a copper-layer index only.
function drillProfile(el,ids,layer){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.id='drillProfile';
  svg.setAttribute('viewBox','0 0 304 100');
  svg.setAttribute('role','img');
  svg.setAttribute('aria-label','孔跨层示意，按层号等距。橙色为推定扩径范围。');
  const x=z=>23+(z-1)*6;
  function shape(tag,attrs,content){
    const node=document.createElementNS(svg.namespaceURI,tag);
    for(const [key,value]of Object.entries(attrs))node.setAttribute(key,String(value));
    if(content!==undefined)node.textContent=content;
    svg.append(node);
    return node;
  }
  const label=(px,py,t,color='#b9cbd3',anchor='start')=>shape('text',{x:px,y:py,fill:color,'text-anchor':anchor},t);
  shape('rect',{x:23,y:20,width:156,height:50,fill:'#203a43'});
  shape('rect',{x:179,y:20,width:108,height:50,fill:'#213143'});
  for(const [k,id]of ids.entries()){
    const y=27+25*k,[,,start,end]=D.barrels[viaIndex.get(id)];
    const hue=k?'#88c7ff':'#ffd078';
    label(6,y+10,k?'B':'A',hue);
    shape('rect',{x:x(start),y,width:(end-start+1)*6,height:12,fill:hue,rx:2,'data-zone':id});
    const cut=D.recess[id];
    if(cut){
      const [a,b]=cut.direction;
      shape('rect',{x:x(Math.min(a,b)),y:y+3,width:(Math.abs(a-b)+1)*6,height:6,fill:'#bf552d','data-enlarged':id});
    }
  }
  for(let i=1;i<=45;i++)shape('line',{x1:x(i),y1:20,x2:x(i),y2:70,stroke:i===27?'#c7dcea':'#0f1d24',opacity:i===27?.95:.42});
  shape('rect',{x:x(layer),y:19,width:6,height:52,fill:'none',stroke:'#eee','stroke-width':1.1});
  label(x(1),14,'L1');
  label(174,14,'26',undefined,'end');
  label(184,14,'27');
  label(x(45),14,'L44',undefined,'end');
  label(x(1),90,'孔跨层  ·  等距示意');
  label(x(45),90,'推定扩径', '#ffab7f','end');
  shape('rect',{x:216,y:83,width:13,height:6,fill:'#bf552d'});
  el.append(svg);
}
function webQuery(term){
  const m=/^WEB-(X-)?([1-9]|[1-3][0-9]|4[0-4])$/.exec(term);
  if(!m)return false;
  webAt(Number(m[2]),Boolean(m[1]));
  return true;
}
function webAt(layer,foreign=false){
  const witness=D.webs[foreign?'foreign':'closest'][layer];
  const ids=witness.ids;
  const holes=ids.map(id=>{
    const [x,y,first,last,d]=D.barrels[viaIndex.get(id)];
    const r=D.recess[id];
    let used=d;
    if(r){
      const [u,v]=r.direction;
      if(layer>=Math.min(u,v)&&layer<=Math.max(u,v))used=r.diameter;
    }
    return {id,x,y,first,last,d,used,net:D.drillInfo[viaIndex.get(id)][1]};
  });
  const [a,b]=holes;
  const gap=Math.hypot(b.x-a.x,b.y-a.y)-(a.used+b.used)/2;
  if(Math.abs(gap-witness.gap_mm)>1e-8)throw Error('孔间距与记录不符');
  $('vias').checked=true;
  reviewAt({kind:'web',label:(foreign?'WEB-X-':'WEB-')+layer,xy:[(a.x+b.x)/2,(a.y+b.y)/2],
    layer,ids,holes,gap,foreign,title:foreign?'本层异网最小孔距':'本层最小孔距'});
}
function webDetails(el,r,row){
  const {ids,holes,foreign,layer}=r;
  row('孔边到孔边',r.gap.toFixed(6)+' mm');
  const controls=element('div','drillActions');
  controls.append(jumpActions('webPrevious','上一层',()=>webAt(layer-1,foreign),layer>1),
    jumpActions('webNext','下一层',()=>webAt(layer+1,foreign),layer<44),
    jumpActions('webChange',foreign?'看全部孔':'只看异网',()=>webAt(layer,!foreign)));
  el.append(controls);
  drillProfile(el,ids,layer);
  for(const [i,h]of holes.entries()){
    row((i?'B · ':'A · ')+h.id,h.net);
    row(L(h.first)+' – '+L(h.last),'Ø '+h.d.toFixed(4)+(h.used>h.d?' → '+h.used.toFixed(4):'')+' mm');
  }
  const jumps=element('div','drillActions');
  jumps.append(...ids.map(id=>holeButton(id)));
  el.append(jumps,element('p','muted','切层后重新选取最小值，并列时显示其中一组。只对经过的层采用推定扩径。层号不能换算成钻深，计算未扣制造公差。'));
  $('fitPair').textContent='重定位';$('focusLayer').textContent='退出定位';
}
function paintWeb(r){
  const [a,b]=r.holes,d=Math.hypot(b.x-a.x,b.y-a.y);
  const ux=(b.x-a.x)/d,uy=(b.y-a.y)/d;
  g.save();
  for(const [i,h]of r.holes.entries()){
    const hue=i?'#88c7ff':'#ffd078';
    g.lineWidth=2/s;g.strokeStyle=hue;g.setLineDash([]);
    g.beginPath();g.arc(h.x,h.y,h.d/2,0,Math.PI*2);g.stroke();
    if(h.used>h.d){
      g.lineWidth=2/s;g.strokeStyle='#ff9a68';g.setLineDash([6/s,4/s]);
      g.beginPath();g.arc(h.x,h.y,h.used/2,0,Math.PI*2);g.stroke();
    }
    g.setLineDash([]);
    textAt(h.x,h.y+(h.y>r.xy[1]?1:-1)*(h.used/2+21/s),(i?'B · ':'A · ')+h.id,hue,12);
  }
  const p=[a.x+ux*a.used/2,a.y+uy*a.used/2],q=[b.x-ux*b.used/2,b.y-uy*b.used/2];
  g.lineWidth=2/s;g.strokeStyle='#fff9ce';
  g.beginPath();g.moveTo(...p);g.lineTo(...q);g.stroke();
  for(const [x,y] of [p,q])disc(x,y,3.6/s,'#fff9ce');
  textAt(r.xy[0]-uy*18/s,r.xy[1]+ux*18/s,(r.gap*1000).toFixed(3)+' µm','#fff9ce',13);
  g.restore();
}
function webBrief(box){
  box.append(element('h3','','同层孔边距'),element('p','','输入 WEB-27 查第 27 层的最小孔边距。WEB-X-12 只比较不同网络。'),
    jumpActions('webAll','L27 · 全部孔',()=>webAt(27)),
    jumpActions('webDifferent','L12 · 不同网络',()=>webAt(12,true)));
}
