'use strict';
const $=id=>document.getElementById(id);
const D=JSON.parse($('data').textContent),C=$('board');
$('data').remove();
const [width,height,thick]=D.bbox, pi=Math.PI;
const signed=x=>(x>=0?'+':'')+x.toFixed(4);
const mm=x=>x.toFixed(4);
const dot=(a,b)=>a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const relative=(p,q)=>p.map((x,i)=>x-q[i]);
const offset=(p,face)=>[p.axis[0]-width/2,face*thick/2,height/2-p.axis[1]];
const clamp=(x,a,b)=>Math.min(Math.max(a,x),b);
let heading=-0.42,tilt=.72,zoom=1,panX=0,panY=0,anchor=null;
let active=D.mounts.find(p=>Math.abs(p.delta_mm)===Math.max(...D.mounts.map(t=>Math.abs(t.delta_mm))));
let skin=true,frame=0,renderer=null;

function projection(){
  const w=C.clientWidth,h=C.clientHeight;
  const [cs,sn,a,b]=[Math.cos(heading),Math.sin(heading),Math.cos(tilt),Math.sin(tilt)];
  const u=[cs,0,-sn],v=[-sn*a,b,-cs*a],n=[sn*b,a,cs*b],face=a<0?-1:1;
  const rw=Math.abs(cs)*width+Math.abs(sn)*height;
  const rh=(Math.abs(sn)*width+Math.abs(cs)*height)*Math.abs(a)+thick*Math.abs(b);
  const fit=Math.max(.01,Math.min((w-(w<600?32:72))/rw,(h-86)/rh));
  const scale=fit*zoom;
  const origin=anchor?offset(anchor,face):[0,0,0];
  function point(p){
    const delta=relative(offset(p,face),origin);
    return [w/2+panX+scale*dot(u,delta),h/2+panY-scale*dot(v,delta)];
  }
  return {u,v,n,w,h,fit,scale,face,origin,point};
}

async function preview(){
  const gl=C.getContext('webgl2',{alpha:true,antialias:true,preserveDrawingBuffer:true});
  if(!gl)throw Error('当前浏览器不支持 WebGL 2，可导出 GLB 检查板体');
  const program=gl.createProgram();
  function attach(type,code){
    const shader=gl.createShader(type);
    gl.shaderSource(shader,code);gl.compileShader(shader);
    if(!gl.getShaderParameter(shader,gl.COMPILE_STATUS))throw Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program,shader);
  }
  attach(gl.VERTEX_SHADER,`#version 300 es
    layout(location=0) in vec3 mm;
    uniform vec3 rightward, upward, normal, centre;
    uniform vec2 span, shift;
    out vec3 world;
    void main(){
      world=mm*1000.;
      vec3 delta=world-centre;
      gl_Position=vec4(vec2(dot(rightward,delta),dot(upward,delta))*span+shift,-dot(normal,world)*0.003,1.);
    }`);
  attach(gl.FRAGMENT_SHADER,`#version 300 es
    precision highp float;
    in vec3 world;
    uniform vec3 hole;
    uniform bool showLayer;
    uniform sampler2D outside1;
    uniform sampler2D outside44;
    out vec4 color;
    void main(){
      vec3 norm=normalize(cross(dFdx(world),dFdy(world)));
      // 720/265 = 2.716981..., 1008/370 = 2.72432..., fit the smaller one.
      vec2 uv=.5+world.xz*(720./265.)/vec2(1040.,760.);
      vec3 front=texture(outside1,uv).rgb;
      vec3 back=texture(outside44,uv).rgb;
      vec3 mask=vec3(.076,.355,.275);
      vec3 surface=showLayer?mix(mask,world.y>0.?front:back,.92):mask;
      vec3 material=abs(norm.y)>.92?surface:vec3(.65,.50,.29);
      float lambert=max(0.,dot(norm,normalize(vec3(-.31,1.,-.43)*vec3(1.,sign(world.y),1.))));
      vec3 rgb=material*(.58+.48*lambert);
      if(abs(norm.y)<.92)rgb*=.60+.35*abs(world.y)/2.81;
      float ring=abs(length(world.xz-hole.xy)-hole.z);
      float highlight=(1.-smoothstep(.045,.06+max(fwidth(ring),.01),ring))*step(.92,abs(norm.y));
      color=vec4(mix(rgb,vec3(1.,.84,.44),highlight),1.);
    }`);
  gl.linkProgram(program);
  if(!gl.getProgramParameter(program,gl.LINK_STATUS))throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const loc=name=>gl.getUniformLocation(program,name);
  const raw=Uint8Array.from(atob(D.mesh),c=>c.charCodeAt(0));
  const head=new DataView(raw.buffer);
  const n=head.getUint32(12,true),start=n+28,split=D.solid.vertices*12;
  if(head.getUint32(0,true)!==0x46546c67 || head.getUint32(8,true)!==raw.length || start+split+D.solid.triangles*12!==raw.length)throw Error('GLB 数据不完整');
  for(const [target,data] of [[gl.ARRAY_BUFFER,raw.subarray(start,start+split)],[gl.ELEMENT_ARRAY_BUFFER,raw.subarray(start+split)]]){
    gl.bindBuffer(target,gl.createBuffer());gl.bufferData(target,data,gl.STATIC_DRAW);
  }
  gl.enableVertexAttribArray(0);gl.vertexAttribPointer(0,3,gl.FLOAT,false,0,0);
  gl.enable(gl.DEPTH_TEST);gl.enable(gl.CULL_FACE);
  for(const [slot,img,key] of [[0,D.front,'outside1'],[1,D.back,'outside44']]){
    const image=new Image();image.src='data:image/png;base64,'+img;await image.decode();
    if(image.width!==1820||image.height!==1330)throw Error('投影图尺寸错误');
    gl.activeTexture(gl.TEXTURE0+slot);
    gl.bindTexture(gl.TEXTURE_2D,gl.createTexture());
    gl.texImage2D(gl.TEXTURE_2D,0,gl.RGBA,gl.RGBA,gl.UNSIGNED_BYTE,image);
    gl.generateMipmap(gl.TEXTURE_2D);
    gl.uniform1i(loc(key),slot);
  }
  $('notice').hidden=true;
  return m=>{
    const dpr=Math.min(2,window.devicePixelRatio||1);
    const w=Math.round(m.w*dpr),h=Math.round(m.h*dpr);
    if(C.width!==w||C.height!==h){C.width=w;C.height=h}
    gl.viewport(0,0,w,h);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    for(const [key,val]of [['rightward',m.u],['upward',m.v],['normal',m.n],['centre',m.origin]]){
      gl.uniform3fv(loc(key),val);
    }
    gl.uniform2f(loc('span'),2*m.scale/m.w,2*m.scale/m.h);
    gl.uniform2f(loc('shift'),2*panX/m.w,-2*panY/m.h);
    const [x,,z]=offset(active,m.face);
    gl.uniform3f(loc('hole'),x,z,active.brd_dia_mm/2);
    gl.uniform1i(loc('showLayer'),skin?1:0);
    gl.drawElements(gl.TRIANGLES,D.solid.triangles*3,gl.UNSIGNED_INT,0);
    if(gl.getError()!==gl.NO_ERROR)throw Error('WebGL 绘制失败');
  };
}

function paint(){
  frame=0;if(!renderer)return;
  const m=projection();
  renderer(m);
  const [x,y]=m.point(active);
  $('cursor').hidden=x<2||x>m.w-2||y<2||y>m.h-2;
  const size=Math.max(22,active.brd_dia_mm*m.scale+10);
  Object.assign($('cursor').style,{left:x+'px',top:y+'px',width:size+'px',height:size+'px'});
  $('modelNo').textContent=active.refdes;
  $('face').textContent=skin?(m.face>0?'L01 · 正面':'L44 · 背面'):'板体';
  $('factor').textContent=zoom.toFixed(1)+'×';
  const units=[.05,.1,.2,.5,1,2,5,10,20,50,100].filter(n=>n*m.scale<Math.min(115,m.w*.25)).at(-1)||.05;
  $('ruler').style.width=units*m.scale+'px';
  $('length').textContent=units+' mm';
  for(const [id,on] of [['top',tilt===0&&heading===0],['bottom',tilt===pi&&heading===0],['iso',tilt===.72&&heading===-.42],['skin',skin]]){
    $(id).setAttribute('aria-pressed',String(on));
  }
  document.documentElement.dataset.ready='R8';
}
function redraw(){if(!frame)frame=requestAnimationFrame(paint)}
function reset(){anchor=null;panX=panY=0;zoom=1;redraw()}
function rotate(theta,phi){heading=theta;tilt=phi;redraw()}
function focus(){
  anchor=active;panX=panY=0;
  zoom=clamp(Math.min(C.clientWidth,C.clientHeight)/(projection().fit*Math.max(18,active.brd_dia_mm*4)),2,64);
  redraw();
}
function magnify(by,x=0,y=0){
  const next=clamp(zoom*by,.45,80);
  panX=x+(panX-x)*next/zoom;panY=y+(panY-y)*next/zoom;zoom=next;redraw();
}
function mark(p,locate=false){
  active=p;
  $('ref').textContent=p.refdes;
  $('kind').textContent=p.key+'　'+(p.connected?'有网络连接':'未接网');
  $('props').replaceChildren();
  for(const [label,value] of [['X',p.axis[0].toFixed(6)],['Y',p.axis[1].toFixed(6)],['BRD 孔径',mm(p.brd_dia_mm)],['STEP 孔径',mm(p.step_dia_mm)],['孔径差',signed(p.delta_mm)]]){
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=label;dd.textContent=value;$('props').append(dt,dd);
  }
  for(const btn of $('list').querySelectorAll('button'))btn.setAttribute('aria-pressed',String(btn.dataset.ref===p.refdes));
  if(locate||anchor)focus();else redraw();
}
function items(){
  const group=$('group').value,key=$('find').value.toUpperCase().trim();
  const allowed=p=>group==='wired'?p.connected:group==='free'?!p.connected:!group||signed(p.delta_mm)===group;
  const list=D.mounts.filter(p=>allowed(p)&&(!key||p.refdes.includes(key)||p.key.includes(key)));
  $('counter').textContent=list.length+' / '+D.mounts.length;
  $('list').replaceChildren();
  for(const p of list){
    const b=document.createElement('button');
    b.dataset.ref=p.refdes;
    for(const v of [p.refdes,mm(p.brd_dia_mm),signed(p.delta_mm)]){
      const el=document.createElement('span');el.textContent=v;
      if(v.startsWith('-'))el.className='negative';
      b.append(el);
    }
    b.onclick=()=>mark(p,true);
    $('list').append(b);
  }
  if(!list.length){
    const empty=document.createElement('p');empty.textContent='未找到匹配孔位';$('list').append(empty);
  }
  const match=list.find(p=>p.refdes===key||p.key===key);
  mark(match||(list.includes(active)?active:list[0])||active);
  const current=$("list").querySelector("[aria-pressed=true]");
  if(current)$("list").scrollTop=current.offsetTop-$("list").firstElementChild.offsetTop-54;
}
function pick(x,y){
  const m=projection();
  let best=null,dist=Infinity;
  for(const p of D.mounts){
    const [u,v]=m.point(p),d=Math.hypot(x-u,y-v);
    if(d<dist && d<Math.max(10,m.scale*p.brd_dia_mm/2+3)){best=p;dist=d}
  }
  if(!best)return;
  if(!$('list').querySelector('[data-ref="'+best.refdes+'"]')){$('find').value=$('group').value='';items()}
  mark(best);
  const b=$('list').querySelector('[aria-pressed=true]');
  if(b)$('list').scrollTop=b.offsetTop-$('list').firstElementChild.offsetTop-54;
}


function controls(){
  for(const delta of [...new Set(D.mounts.map(p=>p.delta_mm))].sort((a,b)=>a-b)){
    const opt=document.createElement('option');opt.value=signed(delta);opt.textContent='差 '+opt.value;$('group').append(opt);
  }
  $('model').href='data:model/gltf-binary;base64,'+D.mesh;
  const csv=['reference,hole_id,x_mm,y_mm,connected,board_mm,assembly_mm,delta_mm',...D.mounts.map(p=>[p.refdes,p.key,...p.axis,p.connected,p.brd_dia_mm,p.step_dia_mm,p.delta_mm].join(','))].join('\r\n');
  $('table').href='data:text/csv;charset=utf-8,'+encodeURIComponent(csv);
  $('find').oninput=$('group').onchange=items;
  $('find').onkeydown=e=>{if(e.key==='Enter'&&$('list').querySelector('button'))focus()};
  $('top').onclick=()=>rotate(0,0);
  $('bottom').onclick=()=>rotate(0,pi);
  $('iso').onclick=()=>rotate(-.42,.72);
  $('home').onclick=reset;
  $('focus').onclick=focus;
  $('skin').onclick=()=>{skin=!skin;redraw()};
  $('plus').onclick=()=>magnify(1.45);
  $('minus').onclick=()=>magnify(1/1.45);
  const fingers=new Map();
  let moved=false,start;
  const midpoint=()=>{
    const [[x,y],[u,v]]=[...fingers.values()];
    return [(x+u)/2,(y+v)/2,Math.max(1,Math.hypot(x-u,y-v))];
  };
  C.onpointerdown=e=>{
    C.setPointerCapture(e.pointerId);
    fingers.set(e.pointerId,[e.clientX,e.clientY]);
    start=[e.clientX,e.clientY];moved=fingers.size>1;
  };
  C.onpointermove=e=>{
    if(!fingers.has(e.pointerId))return;
    const [x,y]=fingers.get(e.pointerId),dx=e.clientX-x,dy=e.clientY-y;
    const old=fingers.size===2?midpoint():null;
    if(!moved&&Math.hypot(e.clientX-start[0],e.clientY-start[1])<4)return;
    moved=true;
    fingers.set(e.pointerId,[e.clientX,e.clientY]);
    if(old){
      const [u,v,d]=midpoint(),r=C.getBoundingClientRect();
      magnify(d/old[2],old[0]-r.left-r.width/2,old[1]-r.top-r.height/2);
      panX+=u-old[0];panY+=v-old[1];
    }else if(e.shiftKey||e.buttons===2||e.buttons===4){panX+=dx;panY+=dy}
    else{heading+=dx*.008;tilt+=dy*.008}
    redraw();
  };
  C.onpointercancel=e=>{fingers.delete(e.pointerId);moved=true};
  C.onpointerup=e=>{
    fingers.delete(e.pointerId);
    if(!moved){
      const r=C.getBoundingClientRect();pick(e.clientX-r.left,e.clientY-r.top);
    }
  };
  C.oncontextmenu=e=>e.preventDefault();
  C.addEventListener('wheel',e=>{
    e.preventDefault();
    const r=C.getBoundingClientRect();
    magnify(Math.exp(-e.deltaY*.0017),e.clientX-r.x-r.width/2,e.clientY-r.y-r.height/2);
  },{passive:false});
  C.onkeydown=e=>{
    const k=e.key;
    if(k==='0'){rotate(-.42,.72);reset()}
    else if(k==='+'||k==='=')magnify(1.3);
    else if(k==='-')magnify(1/1.3);
    else if(k.startsWith('Arrow')){
      const dx=(k==='ArrowRight')-(k==='ArrowLeft'),dy=(k==='ArrowDown')-(k==='ArrowUp');
      if(e.shiftKey){panX+=dx*25;panY+=dy*25;redraw()}
      else rotate(heading+dx*.1,tilt+dy*.1);
    }else return;
    e.preventDefault();
  };
  new ResizeObserver(redraw).observe(C);
  items();
}
controls();
preview().then(run=>{renderer=run;redraw()}).catch(err=>{
  $('notice').textContent=err.message;
  document.documentElement.dataset.ready='failed';
});
