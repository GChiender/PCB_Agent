"use strict";
const byId = id => document.getElementById(id);
const DATA = JSON.parse(byId("dataset").textContent);
const {bank,types,history:revisions,misreads,states} = DATA;
const actions = {start:"开始",observe:"观察",wrong:"保留错误",repair:"返修",verify:"复测",correct:"核对正确做法",missing:"补证",stop:"停止"};
const topics = {cases:"案例目录",replay:"版本记录",misses:"误检记录"};
const results = {
  wrong:"等待返修和复测", failed:"复测未通过，退回重查",
  matched:"复测相符，保留返修记录", right:"进入人工复核",unknown:"证据不足，暂停判断"
};
const smallScreen = matchMedia("(max-width:760px)");
const fields = ["title","stage","tags","wrong","right","cause","repair","test","limit","evidence"];
const esc = value => String(value).replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[ch]);
const label = id => esc(bank[id].title);
const query = byId("query"), stage = byId("stage"), kind = byId("kind"), list = byId("list");
const drawer=byId("drawer"), slot=byId("case");
const active = (k,id) => k===id?"true":"false";
const number = n => n.toLocaleString("en-US");
const saved=new Map();
const scopeKey=()=>key+"@"+(version?.revision||"main");
let mode="cases",key="C035",version=null,decision="",events=[],hits=[];
for(const s of new Set(Object.values(bank).map(c=>c.stage))) stage.add(new Option(s,s));
for(const [k,v] of Object.entries(types)) kind.add(new Option(v+" · "+DATA.summary[k],k));

function norm(s){
  return s.toLowerCase().replace(/(?<!\d)(\d{1,3}(?:,\d{3})+)(?!\d)/g, s=>s.replaceAll(",",""));
}
function tokens(s){
  const words=norm(s).match(/[a-z0-9]+(?:[._-][a-z0-9]+)*|[\u3400-\u9fff]+/g)||[];
  return words.flatMap(w=>/^[a-z0-9]/.test(w)||w.length===1?[w]:Array.from({length:w.length-1},(_,i)=>w.slice(i,i+2)));
}
const ignored=new Set(tokens("为什么 如何 怎么 怎样 做 处理 有没有 能否 可以 是否 是不是 什么 哪些 需要 多少 为何 几个 直接 的 吗 什么情况"));
const source=Object.values(bank).map(c=>{
  const text=fields.map(f=>c[f]).join(" ");
  return {c,index:new Set(tokens(text)),title:new Set(tokens(c.title)),tags:new Set(tokens(c.tags)),full:norm(text)};
});
const weights=new Map();
for(const s of source)for(const t of s.index) weights.set(t,(weights.get(t)||0)+1);

function lookup(text){
  const q=norm(text.trim());
  const keys=/^(?:c[0-9]+(?:-[a-z]+)?|ice[0-9]+)$/i.test(q);
  const words=[...new Set(tokens(q))].filter(w=>!ignored.has(w)&&!(w.length===2&&/[的是了呢吗]/.test(w)));
  const objects=words.filter(w=>/^(?:[a-z]+\d+\.[a-z0-9]+|tsc\d+_[a-z0-9]+|anon_\d+|[av]\d{5,}(?:_\d+)?)$/.test(w));
  const found=[];
  for(const {c,index,title,tags,full} of source){
    if(mode==="misses"&&!misreads[c.id])continue;
    if((stage.value&&stage.value!==c.stage)||(kind.value&&kind.value!==c.kind))continue;
    let score=0;
    if(!q)score=1;
    else if(keys)score=[c.id,c.card,c.id+"-E",c.id+"-C"].includes(q.toUpperCase())?100:0;
    else if(objects.every(w=>index.has(w))){
      if(fields.some(f=>norm(c[f])===q))score+=100000;
      if(full.includes(q))score+=100;
      for(const w of words){
        if(index.has(w)){
          const weight=Math.log(1+source.length/weights.get(w));
          score+=weight*(title.has(w)?5:tags.has(w)?2:1);
        }
      }
      if(mode==="misses"){
        const extra=misreads[c.id],more=new Set(tokens([extra.question,extra.cause,extra.solution,extra.retry].join(" ")));
        score+=words.filter(w=>more.has(w)).length*4;
      }
    }
    if(score)found.push({key:c.id,id:c.id,title:c.title,kind:mode==="misses"?(misreads[c.id].group==="reserve"?"留出题":"调试题"):c.stage,score});
  }
  return found.sort((a,b)=>b.score-a.score);
}

function drawList(focus=false){
  const replay=mode==="replay";
  byId("filters").hidden=replay;
  query.parentElement.hidden=replay;
  byId("listTitle").textContent=topics[mode];
  hits=replay?revisions.map(r=>({key:r.cases[0],id:"R"+r.revision,title:bank[r.cases[0]].title,kind:number(r.total)+" 条告警"})):lookup(query.value);
  const total=replay?revisions.length:mode==="misses"?Object.keys(misreads).length:source.length;
  byId("tally").textContent=(smallScreen.matches?topics[mode]:"显示")+"　"+hits.length+" / "+total;
  list.innerHTML=hits.map(o=>`<button class="hit" data-target="${o.id}" aria-current="${active(o.key,key)}">
       <span class="row"><code>${o.id}</code>${esc(o.kind)}</span><b>${esc(o.title)}</b></button>`).join("")
      ||'<div class="empty">未找到符合条件的记录。请核对对象编号或重置筛选。</div>';
  const current=list.querySelector('[aria-current=true]');
  if(current&&focus){
    const top=current.offsetTop-list.offsetTop;
    if(top<list.scrollTop||top+current.offsetHeight>list.scrollTop+list.clientHeight)
      list.scrollTop=hits.length>4?Math.max(0,list.children[Math.max(0,hits.findIndex(x=>x.key===key)-3)].offsetTop-list.offsetTop):0;
  }else if(!current)list.scrollTop=0;
}

function menu(open){
  drawer.classList.toggle("open",open);
  byId("fold").textContent=open?"收起目录":"展开目录";
  byId("toggle").setAttribute("aria-expanded",String(open||!smallScreen.matches));
  byId("toggle").tabIndex=smallScreen.matches?0:-1;
}
function clearSearch(){
  query.value="";stage.value="";kind.value="";
}
function related(k){
  return `<button class="related" data-jump="${k}"><code>${k}</code><span>${label(k)}</span></button>`;
}
function sources(c){
  const links=c.refs.map((item,i)=>{
    const href=item.kind==="lab"?item.url.replace(/^\.\.\/ice44\//,"../"):item.url;
    return `<a href="${esc(href)}" target="_blank" rel="noopener noreferrer"><code>${String(i+1).padStart(2,"0")}</code><span>${esc(item.label)}</span><span class="type">${{lab:"本地",doc:"文档 ↗",video:"录像 ↗"}[item.kind]}</span></a>`;
  }).join("");
  const others=c.incoming.filter(id=>!c.related.includes(id));
  return `<section class="sources"><h2>核验依据</h2>${links}<h2>关联案例</h2>${c.related.map(related).join("")}
    ${others.length?`<details><summary>另有 ${others.length} 条反向引用</summary>${others.map(related).join("")}</details>`:""}
    ${misreads[c.id]&&mode!=="misses"?`<button class="small" data-miss="${c.id}">查看这道题的误检记录 →</button>`:""}
    </section>`;
}

function timeline(c){
  const r=revisions.find(v=>v.cases.includes(c.id));
  if(!r)return "";
  const v=r.revision;
  return `<div class="trace"><span>版本证据</span><button data-rev="${v}">R${v} · ${number(r.total)} 条</button>
   ${v<12?`<i>→</i><button data-rev="${v+1}">R${v+1} · ${number(revisions[v-3].total)} 条</button>`:""}
   <span class="count">${v===12?"剩余孔投影需核钻深":"整板 DRC"}</span></div>`;
}

function revisionPanel(){
  const r=version;
  const metric=n=>n>0?"+"+n:number(n);
  return `<section class="recap">
    <div class="meta"><code>R4 – R12</code><span>整板 DRC · 历史回放</span></div>
    <div class="versions">${revisions.map(t=>`<button class="ct" data-rev="${t.revision}" aria-pressed="${active(t,r)}">
      <b>R${t.revision}</b><span class="bar"><span style="height:${100*t.total/revisions[0].total}%"></span></span>${number(t.total)}</button>`).join("")}</div>
    <h2>R${r.revision} · ${number(r.total)} 条报告${r.delta===null?"":"　较前版 "+metric(r.delta)}</h2>
    <p>${esc(r.reason)}</p><p class="note">${Object.entries(r.issues).map(([k,v])=>esc(k)+" × "+number(v)).join("　")}　飞线 ${r.rats}　异网短接组合 ${r.short_pairs}</p>
    <details><summary>版图摘要与原始报告</summary><p class="gitid">SHA-256 ${r.source}</p>
      ${r.evidence.map(h=>`<a class="small" target="_blank" rel="noopener" href="../${esc(h)}">${esc(h)}</a>`).join("　")}</details>
    <div class="actions">${r.cases.map(k=>`<button class="pill" data-jump="${k}">${k} · ${label(k)}</button>`).join("")}</div></section>`;
}

function errorPanel(){
  const item=misreads[key];
  const row=(name,result)=>`<p class="note match"><span>${name}首位</span><button class="jump" data-jump="${result.top}">${result.top} · ${label(result.top)}</button><span>目标案例${result.rank?"排第 "+result.rank:"未进前五"}</span></p>`;
  return `<section class="recap"><div class="meta"><code>${item.group==="reserve"?"留出题":"调试题"}</code>首次检索记录 · 未改写排名</div>
    <h2>${esc(item.question)}</h2>${row("全文",item.tracks.fts)}${row("混合",item.tracks.hybrid)}
    <p><strong>误判线索　</strong>${esc(item.cause)}</p>
    <p><strong>复查方法　</strong>${esc(item.solution)}</p>
    <button class="pill" data-retry="${esc(item.retry)}">重新查「${esc(item.retry)}」 →</button>
  </section>`;
}

function branch(c,choice){
  const error=choice==="wrong";
  return `<button data-state="${choice}" class="branch ${choice}" aria-pressed="false">
    <strong><svg viewBox="0 0 20 20" width="19" height="19" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true">
      <circle cx="10" cy="10" r="8.5"/><path d="${error?"m6.5 6.5 7 7m-7 0 7-7":"m5 10 3.2 3.25 6.7-6.5"}"/></svg>
      ${error?"错误情景":"正确做法"}<code>${c.id}${error?"-E":"-C"}</code></strong>
    <span class="statement">${esc(c[choice])}</span></button>`;
}
function step(n,name,body){
  return `<div class="step"><i>${n}</i><div><h3>${name}</h3><p>${esc(body)}</p></div></div>`;
}
function detail(){
  const c=bank[key];
  const card=c.card?`<span class="card">·　${c.card}</span>`:"";
  slot.innerHTML=(mode==="replay"?revisionPanel():mode==="misses"?errorPanel():"")+`
    <div class="meta"><code>${key}</code><span class="divider"></span><span>${esc(c.stage)}</span>${card}
     <span class="kind">${esc(types[c.kind])}</span></div>
    <h1>${label(key)}</h1><p class="description">${esc(c.evidence)}</p>
    ${mode==="replay"?"":timeline(c)}
    <svg aria-hidden="true" class="fork" viewBox="0 0 600 24" preserveAspectRatio="none" fill="none" stroke="#b9c9c5" stroke-width="1.1">
      <path d="M300 0v11M147 24v-8q0-5 5-5h296q5 0 5 5v8" vector-effect="non-scaling-stroke"/></svg>
    <div class="pair">${branch(c,"wrong")}${branch(c,"right")}</div>
    <div class="chooser"><span>选择实际做法，查看下一步</span>
      <button class="pill" data-state="unknown" aria-pressed="false">证据不足</button>
      <button class="small" id="save">导出本次记录</button>
    </div>
    <div class="panel">
      <section>
        <h2>原因、修复与复测</h2>
        <div>${step("1","为什么出错",c.cause)}${step("2","怎么修复",c.repair)}${step("3","如何复测",c.test)}</div>
        <div class="actions" id="follow" hidden><span>复测结果</span>
          <button class="pill" data-state="failed">仍不符合</button>
          <button class="pill" data-state="matched">与参考相符</button>
        </div>
        <div id="outcome" role="status" hidden></div>
        <p class="limit"><strong>适用边界</strong>${esc(c.limit)}</p>
      </section>
      ${sources(c)}
    </div>`;
  showState();
}

function showState(){
  const item=states[decision];
  const box=byId("outcome");
  for(const el of slot.querySelectorAll("[data-state]"))
    el.setAttribute("aria-pressed",String(item&&(el.dataset.state===item.branch||el.dataset.state===item.retest)||false));
  byId("follow").hidden=!item||item.branch!=="wrong";
  box.hidden=!item;
  box.innerHTML=item?`<strong><span class="mono">${item.status}</span>${results[decision]}</strong>
    <p>${decision==="unknown"?"补齐原件、版本与测量依据，再选择实际做法。":decision==="wrong"?"按上方步骤修复，复测后选择结果。":decision==="failed"?"保存未通过的副本，重新检查原因，修复后再测。":"本次只核对练习路径，仍需独立工程师复核。"}
    </p><div class="route">${item.steps.map(name=>`<span>${actions[name]}</span>`).join("<span>→</span>")}</div>
    <button class="small" id="again">重新判断</button><button class="small" id="saveTrail">导出本次记录</button>`:"";
}

function selectChoice(next){
  if(!Object.hasOwn(states,next))return;
  if(states[next].retest&&states[decision]?.branch!=="wrong")return;
  if(!events.length||events[events.length-1]!==next)events.push(next);
  decision=next;
  saved.set(scopeKey(),{events:[...events],decision});
  showState();
  const aim=next==="wrong"?byId("follow"):byId("outcome");
  aim.scrollIntoView({block:"nearest"});
}

function save(){
  const scenario=bank[key];
  const payload={scenario,events:events.map(k=>states[k]),scope:"after-submission",release:"BLOCKED",
     signoff:false,claim:"PRACTICE_ONLY",source:DATA.sha,observation:"self-reported",revision:version?.revision||null,
     retrieval:mode==="misses"?misreads[key]:null};
  const file=new Blob([JSON.stringify(payload,null,2)+"\n"],{type:"application/json"});
  const target=document.createElement("a");
  const url=URL.createObjectURL(file);
  target.href=url;target.download="S44-"+key+"-review.json";target.click();
  setTimeout(()=>URL.revokeObjectURL(url),1500);
}

function change(id,reset=true,focus=true){
  version=revisions.find(r=>"R"+r.revision===id)||null;
  const miss=id.startsWith("miss-")&&Object.hasOwn(misreads,id.slice(5));
  const side=/^C\d{3}-[EC]$/.test(id)?id.slice(5):"";
  const desired=version?version.cases[0]:miss?id.slice(5):side?id.slice(0,4):id;
  mode=version?"replay":miss?"misses":"cases";
  key=Object.hasOwn(bank,desired)?desired:"C035";
  const prior=saved.get(scopeKey());
  decision=side==="E"?"wrong":side==="C"?"right":(prior?.decision||"");
  events=prior?[...prior.events]:[];
  if(side&&events[events.length-1]!==decision)events.push(decision);
  if(reset)clearSearch();
  for(const b of document.querySelectorAll("[data-mode]"))b.setAttribute("aria-pressed",active(mode,b.dataset.mode));
  menu(false);
  drawList(focus);
  detail();
  document.title=key+" · "+bank[key].title+" · IceCube";
}
function go(id,reset=true){
  const newHash="#"+id;
  if(location.hash!==newHash)history.pushState(null,"",newHash);
  change(id,reset);
  window.scrollTo(0,0);
}
function filter(){
  drawList();
  menu(true);
  if(hits.length){
    const id=(mode==="misses"?"miss-":"")+hits[0].id;
    if(hits[0].key!==key||!byId("save")){
      history.replaceState(null,"","#"+id);
      change(id,false,false);
      menu(true);
    }
  }else{
    slot.innerHTML='<div class="empty"><h2>没有匹配记录</h2><p>请改用完整对象编号或更短的工程术语。</p><button class="small" id="resetEmpty">重置筛选</button></div>';
  }
}
document.addEventListener("click",e=>{
  const b=e.target.closest("button");
  if(!b)return;
  const v=b.dataset;
  if(v.mode)go({cases:"C035",replay:"R12",misses:"miss-C024"}[v.mode]);
  else if(v.target)go((mode==="misses"?"miss-":"")+v.target,false);
  else if(v.jump)go(v.jump);
  else if(v.rev)go("R"+v.rev);
  else if(v.miss)go("miss-"+v.miss);
  else if(v.retry){go(key);query.value=v.retry;filter()}
  else if(v.state)selectChoice(v.state);
  else if(b.id==="again"){decision="";saved.set(scopeKey(),{events:[...events],decision});showState()}
  else if(b.id==="save"||b.id==="saveTrail")save();
  else if(b.id==="reset"||b.id==="resetEmpty")go(mode==="replay"?"R12":mode==="misses"?"miss-C024":"C035");
  else if(b.id==="toggle")menu(!drawer.classList.contains("open"));
});
query.addEventListener("input",e=>{if(!e.isComposing)filter()});
query.addEventListener("compositionend",filter);
query.addEventListener("keydown",e=>{
  if(e.isComposing)return;
  if(e.key==="Enter"&&hits[0])go((mode==="misses"?"miss-":"")+hits[0].id,false);
});
kind.addEventListener("change",filter);
stage.addEventListener("change",filter);
smallScreen.addEventListener("change",()=>menu(false));
addEventListener("popstate",()=>change(location.hash.slice(1)));
change(location.hash.slice(1));
