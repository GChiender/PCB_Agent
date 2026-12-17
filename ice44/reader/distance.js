// The horizontal coordinate is the mean travelled distance on the two new trunks.
// The ordinate includes both ASIC-side escapes and is signed from U1, also for RX.
let markStation=null;
const signedMM=n=>(n>0?'+':'')+n.toFixed(6)+' mm';
function distancePlot(el,pair){
  const d=pair.delta, a=d.profile, last=a.length-1;
  const block=element('details','launch');block.id='pairPlot';
  const summary=element('summary','', '主干沿线 P − N　·　峰值 '+signedMM(a[d.peak][1]));
  const meter=element('output');meter.id='deltaRead';meter.htmlFor='station';
  const chart=element('canvas');chart.width=640;chart.height=248;chart.id='deltaChart';
  chart.setAttribute('aria-label','横轴为主干平均行程，纵轴为自 U1 过孔累计的长度差。单位均为毫米。');
  const control=element('input');control.type='range';control.id='station';
  control.min='0';control.max=String(last);control.step='1';control.value=String(d.peak);
  control.setAttribute('aria-label','选择主干剖面');
  const group=element('div','drillActions');
  const peak=element('button','','定位峰值');peak.id='peakAt';
  const full=element('button','','查看整对');full.id='wholePair';
  group.append(peak,full);
  block.append(summary,chart,control,meter,group);
  const note=text=>block.append(element('p','plotNote',text));
  note('两线从 U1 的孔心开始累计。横轴只计重画主干的平均行程。竖线标出同参数位置。');
  note('另一端孔心　'+signedMM(d.end_mm)+'　·　原板 '+signedMM(d.before_end_mm));
  note('新主干最小铜距 '+d.nearest_mm.toFixed(6)+' mm。平面几何量不代表时延。');
  el.append(block);

  const unpack=side=>side.fit.slice(1).trim().split(/\s+/).map(Number);
  const posP=unpack(pair.p),posN=unpack(pair.n);
  const point=(path,i)=>[path[2*i],path[2*i+1]];
  const ctx=chart.getContext('2d');
  const x=u=>114+u/a[last][0]*493;
  const high=Math.max(.05,Math.ceil(Math.max(...a.map(r=>r[1]))*20)/20);
  const low=Math.min(-.05,Math.floor(Math.min(...a.map(r=>r[1]))*20)/20);
  const y=v=>22+(high-v)/(high-low)*164;
  function paint(i){
    const line=(a,b,c,e,color,w=2)=>{
      ctx.beginPath();ctx.moveTo(a,b);ctx.lineTo(c,e);ctx.strokeStyle=color;ctx.lineWidth=w;ctx.stroke();
    };
    ctx.fillStyle='#0b1419';ctx.fillRect(0,0,640,248);
    ctx.font='25px monospace';ctx.fillStyle='#c2d1d9';ctx.textAlign='end';
    for(const v of [high,low]){
      ctx.fillText(v.toFixed(2),98,y(v)+8);
      line(114,y(v),607,y(v),'#2a3d44');
    }
    line(114,y(0),607,y(0),'#778992');
    ctx.fillText(a[last][0].toFixed(2)+' mm',616,229);
    ctx.textAlign='start';ctx.fillText('0',108,229);
    ctx.strokeStyle=colors.accent;ctx.lineWidth=4;ctx.beginPath();
    for(const [u,v] of a)ctx.lineTo(x(u),y(v));
    ctx.stroke();
    const [u,v]=a[i];line(x(u),15,x(u),196,colors.gold,3);
    ctx.beginPath();ctx.arc(x(u),y(v),8,0,2*Math.PI);ctx.fillStyle=colors.gold;ctx.fill();
    meter.textContent='行程 '+u.toFixed(3)+' mm　·　'+signedMM(v);
    control.setAttribute('aria-valuetext',meter.textContent);
  }
  const at=()=>{
    const i=Number(control.value);
    const p=point(posP,i),n=point(posN,i);
    markStation={p,n,i,value:a[i][1]};
    paint(i);redraw();
  };
  const zoomIn=()=>{
    const i=Number(control.value);
    if(z!==pair.z){
      z=pair.z;status();
      $('pairPlot').open=true;
      $('station').value=String(i);
      $('station').dispatchEvent(new Event('input'));
      return;
    }
    at();
    const {p,n}=markStation;
    cx=(p[0]+n[0])/2;cy=(p[1]+n[1])/2;
    s=Math.max(base,Math.min(base*370,Math.min(w,h)/3));
    redraw();
  };
  peak.onclick=()=>{control.value=String(d.peak);zoomIn()};
  control.oninput=zoomIn;
  full.onclick=()=>fit(bounds(pair));
  chart.onclick=e=>{
    const u=(e.offsetX*640/chart.clientWidth-114)*a[last][0]/493;
    let ans=0;
    for(let i=1;i<a.length;i++)if(Math.abs(a[i][0]-u)<Math.abs(a[ans][0]-u))ans=i;
    control.value=String(ans);zoomIn();
  };
  block.ontoggle=()=>{
    if(!block.isConnected)return;
    if(block.open)at();else{markStation=null;redraw()}
  };
  paint(d.peak);
}
function drawSection(){
  if(!markStation || mode==='old'||!matchLayer(selected,z))return;
  const {p,n,value}=markStation;
  const x=(p[0]+n[0])/2,y=(p[1]+n[1])/2;
  g.save();g.beginPath();g.moveTo(...p);g.lineTo(...n);
  g.lineWidth=2/s;g.strokeStyle=colors.gold;g.stroke();
  for(const [a,b,c,label] of [[...p,colors.tx,'P'],[...n,colors.rx,'N']]){
    disc(a,b,6/s,'#0d1317');disc(a,b,4/s,c);
    if(s>70)textAt(a+(a-x)*114/s,b+(b-y)*114/s,label,c,13);
  }
  textAt(x,y+Math.abs(p[1]-n[1])/2+55/s,'P − N   '+signedMM(value),colors.gold,13);
  g.restore();
}
