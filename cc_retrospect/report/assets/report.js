(function(){
"use strict";
const $=s=>document.querySelector(s);
const RM=matchMedia("(prefers-reduced-motion: reduce)").matches;
const PH="{"+"{TOKEN}"+"}";
const meta=document.querySelector('meta[name="retrospect-token"]');
const TOKEN=meta&&meta.content&&meta.content!==PH?meta.content:"";
let D=JSON.parse(document.getElementById("data").textContent);
let sel=null,charts={},prev=null,cur="report";
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));

/* resolve a css var to #rrggbb so callers can append alpha hex */
const probe=document.createElement("i");probe.style.cssText="position:absolute;visibility:hidden;pointer-events:none";
function css(n){
  if(!probe.parentNode)document.documentElement.appendChild(probe);
  probe.style.color="";probe.style.color=n.startsWith("--")?`var(${n})`:n;
  const c=getComputedStyle(probe).color,m=c.match(/[\d.]+/g)||["0","0","0"];
  let v=m.slice(0,3).map(Number);
  if(c.startsWith("color("))v=v.map(x=>x*255);
  return "#"+v.map(x=>Math.round(Math.max(0,Math.min(255,x))).toString(16).padStart(2,"0")).join("");
}
const clr=css;

/* ---------- icons (own 24px stroke paths) ---------- */
const P={
clock:'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
coin:'<circle cx="12" cy="12" r="9"/><path d="M14.5 9.2c-.6-.8-1.5-1.2-2.5-1.2-1.4 0-2.5.8-2.5 2s1.1 1.7 2.5 2 2.5.8 2.5 2-1.1 2-2.5 2c-1 0-1.9-.4-2.5-1.2M12 6v2m0 8v2"/>',
tokens:'<path d="M12 3l8 4.5v9L12 21l-8-4.5v-9z"/><path d="M12 12l8-4.5M12 12v9M12 12L4 7.5"/>',
effort:'<path d="M9 11V5a2 2 0 014 0v6"/><path d="M13 9a2 2 0 014 0v3M17 11a2 2 0 014 0v3a7 7 0 01-7 7h-1.5a6 6 0 01-4.7-2.3L4 14.5a1.7 1.7 0 012.6-2.2L9 14"/>',
hourglass:'<path d="M6 3h12M6 21h12M7 3c0 5 5 6 5 9s-5 4-5 9M17 3c0 5-5 6-5 9s5 4 5 9"/>',
book:'<path d="M4 5a2 2 0 012-2h13v16H6a2 2 0 00-2 2z"/><path d="M4 19V5M9 8h6"/>',
repeat:'<path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 013-3h15M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 01-3 3H3"/>',
shield:'<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M9 12l2 2 4-4"/>',
gear:'<circle cx="12" cy="12" r="3"/><path d="M12 2v3M12 19v3M2 12h3M19 12h3M4.9 4.9l2.1 2.1M17 17l2.1 2.1M4.9 19.1L7 17M17 7l2.1-2.1"/>',
wrench:'<path d="M14.7 6.3a4 4 0 005 5l-1 1a4 4 0 01-5-5zM13 11l-9 9 2 2 9-9"/><path d="M15 3.5a4 4 0 00-1.3 5.2l-9.2 9.2"/>',
layers:'<path d="M12 3l9 5-9 5-9-5z"/><path d="M3 13l9 5 9-5M3 17.5l9 5 9-5"/>',
hook:'<path d="M12 3v11a4 4 0 11-4-4"/><circle cx="12" cy="3" r="1"/>',
rule:'<path d="M6 3h9l4 4v14H6z"/><path d="M9 11h7M9 15h7M9 7h3"/>',
config:'<path d="M4 7h10M18 7h2M4 17h2M10 17h10"/><circle cx="16" cy="7" r="2"/><circle cx="8" cy="17" r="2"/>',
tool:'<path d="M14.7 6.3a4 4 0 005 5l-1 1a4 4 0 01-5-5zM13 11l-9 9 2 2 9-9"/>',
mcp:'<path d="M9 3v5M15 3v5M6 8h12v4a6 6 0 01-12 0zM12 18v3"/>',
skill:'<path d="M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8zM19 17l.8 2.2L22 20l-2.2.8L19 23l-.8-2.2L16 20l2.2-.8z"/>',
ok:'<path d="M5 12.5l4.5 4.5L19 7.5"/>',
circle:'<circle cx="12" cy="12" r="7"/>',
undo:'<path d="M9 14L4 9l5-5"/><path d="M4 9h10a6 6 0 010 12h-3"/>',
down:'<path d="M12 5v14M6 13l6 6 6-6"/>',
lock:'<rect x="5" y="11" width="14" height="10" rx="2"/><path d="M8 11V8a4 4 0 018 0v3"/>',
x:'<path d="M6 6l12 12M18 6L6 18"/>',
rocket:'<path d="M5 15c-1.5 1.5-2 5-2 5s3.5-.5 5-2M14 10l-4 4M14 4c3-1 6-1 6-1s0 3-1 6l-6 6-5-5z"/>',
neq:'<path d="M5 9h14M5 15h14M8 19L16 5"/>',
spark:'<path d="M3 17l5-6 4 4 8-9"/>',
git:'<circle cx="6" cy="6" r="2"/><circle cx="6" cy="18" r="2"/><circle cx="18" cy="9" r="2"/><path d="M6 8v8M18 11c0 4-6 3-10 6"/>',
both:'<circle cx="9" cy="12" r="5"/><circle cx="15" cy="12" r="5"/>',
chart:'<path d="M4 20V4M4 20h16M8 16v-5M12 16V8M16 16v-3"/>',
cal:'<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
palette:'<path d="M12 3a9 9 0 100 18c1.5 0 2-1 1.5-2s0-2 1.5-2h2a3 3 0 003-3c0-6-4-11-8-11z"/><circle cx="8" cy="11" r="1"/><circle cx="12" cy="7.5" r="1"/><circle cx="16" cy="11" r="1"/>',
share:'<circle cx="6" cy="12" r="2.5"/><circle cx="18" cy="6" r="2.5"/><circle cx="18" cy="18" r="2.5"/><path d="M8.2 11l7.6-4M8.2 13l7.6 4"/>',
wand:'<path d="M5 19L17 7M15 5l4 4M7 3v3M5.5 4.5h3M19 14v3M17.5 15.5h3"/>',
sun:'<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M5 5l1.5 1.5M17.5 17.5L19 19M5 19l1.5-1.5M17.5 6.5L19 5"/>',
moon:'<path d="M20 14.5A8 8 0 019.5 4 8 8 0 1020 14.5z"/>',
copy:'<rect x="8" y="8" width="12" height="12" rx="2"/><path d="M16 8V6a2 2 0 00-2-2H6a2 2 0 00-2 2v8a2 2 0 002 2h2"/>',
save:'<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>'
};
const ic=(n,extra="")=>`<svg class="i ${extra}" viewBox="0 0 24 24" aria-hidden="true">${P[n]||P.circle}</svg>`;
const CATI={polling:"hourglass",reads:"book",repeats:"repeat",safety:"shield",config:"gear",tools:"wrench",context:"layers"};
const CATK=Object.keys(CATI);
const AX=[["hours","time","clock"],["usd","money","coin"],["tokens","tokens","tokens"],["actions","effort","effort"]];
const HW={both:"both",claude:"spark",codex:"git"};

/* ---------- formatting ---------- */
const nf=new Intl.NumberFormat("en-US");
// Precision rule: hours always show one decimal, so the hero, waiting total and per-fix hours add up.
const nh=new Intl.NumberFormat("en-US",{minimumFractionDigits:1,maximumFractionDigits:1});
function fmt(k,v){
  if(v==null||!isFinite(+v))return "Unknown";
  v=+v;
  if(k==="hours")return Math.abs(v)<1e-9?"0":Math.abs(v)<.05?"<0.1":nh.format(v);
  if(k==="usd")return "$"+nf.format(Math.round(v));
  const a=Math.abs(v);
  if(a>=1e9)return (v/1e9).toFixed(1)+"B";
  if(a>=1e6)return (v/1e6).toFixed(a>=1e8?0:1)+"M";
  if(a>=1e3)return (v/1e3).toFixed(a>=1e5?0:1)+"k";
  return String(Math.round(v));
}
const unit=k=>({hours:"h"}[k]||"");
const fu=(k,v)=>{const s=fmt(k,v);return s==="Unknown"?s:s+(unit(k)?" "+unit(k):"")};
const canUndo=c=>c.status==="applied"&&c.undoable===true&&!!TOKEN;
const ST={proposed:"Proposed",applied:"Applied",reverted:"Previously undone",failed:"Failed",manual:"Manual",conflict:"Conflict"};
const stLabel=s=>ST[s]||s;
/* Negligible saving: hours < 0.05, tokens < 1000, usd < 0.01 (unknown stays unknown). If every fix is negligible the report is "quiet". */
const neg=c=>{const s=c.saving||{},h=s.hours;return h!=null&&h<.05&&!(s.tokens>=1e3)&&!(s.usd>=.01)};
const quiet=()=>D.changes.length>0&&D.changes.every(neg);
const avoid=h=>nh.format(h);
function countUp(el,from,to,k){
  const set=v=>{const s=fmt(k,v);el.innerHTML=s+(s!=="Unknown"&&unit(k)?`<small>${unit(k)}</small>`:"")};
  if(RM||from===to||to==null){set(to);return}
  const t0=performance.now(),dur=500;
  (function f(t){const p=Math.min(1,(t-t0)/dur),e=1-Math.pow(2,-10*p);set(from+(to-from)*e);if(p<1)requestAnimationFrame(f);else set(to)})(t0);
}
const tip=()=>({backgroundColor:css("--card"),borderColor:css("--line"),textStyle:{color:css("--ink")}});
const head=(id,i,t)=>{$(id).innerHTML=ic(i)+esc(t)};

/* ---------- verdict + read-only notice ---------- */
function verdict(){
  const q=quiet(),nq=proposed().length;
  const best=q?null:proposed().filter(c=>c.saving.hours>0).sort((a,b)=>b.saving.hours-a.saving.hours)[0];
  $("#verdict").innerHTML=(TOKEN?"":`<div class="ro">Read-only report. Open it through the cc-retrospect local server to apply or undo changes.</div>`)+
    (best?`<div class="vd">${esc(best.label)}: est. ${avoid(best.saving.hours)} h of agent time could be avoided.</div><div class="vs2">Estimate from session logs. Agent time, not your time. Not yet measured after applying.</div>`:`<div class="vd">${q?"No big waste found in this window. "+(nq?nq+" setup "+(nq===1?"fix is":"fixes are")+" ready to review.":"Setup fixes are already applied."):nq?nq+" changes to review. Saving: Unknown.":"No new changes to review."}</div>`);
}

/* ---------- hero: ring = remaining after/before, faded arc = estimated saving ---------- */
function hero(){
  const el=$("#hero");
  el.innerHTML=AX.map(([k,a,i])=>`<div class="hc rise" style="--a:var(--${a})" data-k="${k}">
    <div class="ring"><svg viewBox="0 0 120 120" role="img" aria-label="${k} estimated saving"><circle class="tr" cx="60" cy="60" r="50"/><circle class="b" cx="60" cy="60" r="50"/><circle class="a" cx="60" cy="60" r="50"/></svg><div class="ic">${ic(i)}</div></div>
    <div class="big mono"></div><span class="cap">Estimate</span><div class="was mono"></div><div class="delta mono"></div></div>`).join("");
  const C=2*Math.PI*50;
  el.querySelectorAll(".hc").forEach(card=>{
    const k=card.dataset.k,m=D.metrics[k],pm=prev&&prev.metrics[k];
    const frac=m.before?Math.min(1,m.after/m.before):1,pfrac=pm&&pm.before?Math.min(1,pm.after/pm.before):1;
    const a=card.querySelector(".a"),b=card.querySelector(".b");
    a.style.strokeDasharray=C;
    b.style.strokeDasharray=`0 ${C*frac} ${C*(1-frac)} ${C}`;
    a.style.transition="none";a.style.strokeDashoffset=C*(1-pfrac);
    requestAnimationFrame(()=>requestAnimationFrame(()=>{a.style.transition=RM?"none":"";a.style.strokeDashoffset=C*(1-frac)}));
    const sv=x=>x&&x.before!=null&&x.after!=null?x.before-x.after:null;
    if(quiet())card.querySelector(".big").textContent="None";else
    countUp(card.querySelector(".big"),pm&&sv(pm)!=null?sv(pm):0,sv(m),k);
    card.querySelector(".was").innerHTML=`of ${fu(k,m.before)} total`;
    const pct=m.before?Math.round((1-m.after/m.before)*100):0;
    card.querySelector(".delta").innerHTML=quiet()?"":`${ic("down")}${pct}%`;
    if(quiet())card.querySelector(".cap").textContent="Nothing measurable yet";
    if(prev)card.classList.add("flash");
  });
}

/* ---------- duel (css bars, each row captioned) ---------- */
function duelRows(rows,fmtk){
  return rows.map(r=>`<div class="row" style="--a:${r.col}"><div class="rl">${ic(r.ic)}${esc(r.l)}</div><div class="bars"><div class="half l"><i data-w="${r.c}"></i><b>${fmtk(r.cv)}</b></div><div class="half r"><i data-w="${r.x}"></i><b>${fmtk(r.xv)}</b></div></div></div>`).join("");
}
function duel(){
  const cl=D.harnesses.find(h=>h.id==="claude")||{},cx=D.harnesses.find(h=>h.id==="codex")||{};
  const keys={hours:"est_hours",usd:"est_usd",tokens:"est_tokens",actions:"calls"};
  const hd=`<div class="vs"><div class="cl">Claude Code ${ic("spark")}</div><div class="cx">${ic("git")} Codex</div></div>`;
  const axR=AX.map(([k,a,i])=>{const c=cl[keys[k]]||0,x=cx[keys[k]]||0,mx=Math.max(c,x)||1;return {l:k==="usd"?"money":k==="actions"?"calls":k==="hours"?"time":k,col:css("--"+a),ic:i,c:c/mx*100,x:x/mx*100,cv:c,xv:x,k}});
  const axHtml=axR.map(r=>duelRows([r],v=>fu(r.k,v))).join("");
  const val=(h,c)=>((h.categories||[]).find(z=>z.label===c)||{}).value||0;
  const cm=Math.max(1,...CATK.map(c=>Math.max(val(cl,c),val(cx,c))));
  const catR=CATK.map((c,i)=>({l:c,ic:CATI[c],col:css("--c"+(i+1)),c:val(cl,c)/cm*100,x:val(cx,c)/cm*100,cv:val(cl,c),xv:val(cx,c)})).filter(r=>r.cv||r.xv);
  $("#duel").innerHTML=`<div class="panel"><div class="pt">Totals</div>${hd}${axHtml}</div><div class="panel"><div class="pt">Hours by category</div>${hd}${duelRows(catR,v=>fu("hours",v))}</div>`;
  requestAnimationFrame(()=>requestAnimationFrame(()=>document.querySelectorAll("#duel i").forEach(i=>i.style.width=i.dataset.w+"%")));
}

/* ---------- charts ---------- */
function chart(id){
  let c=charts[id];const el=document.getElementById(id);
  if(!el)return null;
  if(c&&c.getDom()!==el){c.dispose();c=null}
  if(!c){c=echarts.init(el,null,{renderer:"canvas"});charts[id]=c}
  return c;
}
const txt=()=>({color:css("--mute"),fontFamily:"inherit"});
const fById=()=>Object.fromEntries(D.findings.map(f=>[f.id,f]));
const catCol=c=>css("--c"+(Math.max(0,CATK.indexOf(c))+1));

function tree(){
  const cats={};
  D.findings.filter(f=>f.est_hours>0).forEach(f=>{(cats[f.category]=cats[f.category]||[]).push(f)});
  const data=Object.entries(cats).map(([c,fs])=>{const col=catCol(c);return {name:c,itemStyle:{borderColor:css("--card"),color:col},
    children:fs.map(f=>({name:f.label,id:f.id,value:f.est_hours,itemStyle:{color:col}}))}});
  chart("tree").setOption({animationDuration:900,tooltip:{...tip(),formatter:p=>`${esc(p.name)}<br><b>${fu("hours",p.value)}</b>`},
    series:[{type:"treemap",roam:false,nodeClick:false,breadcrumb:{show:false},left:0,top:0,right:0,bottom:0,
      levels:[{itemStyle:{borderColor:css("--card"),borderWidth:4,gapWidth:4}},{colorSaturation:[.55,.85],itemStyle:{borderRadius:10,borderWidth:0,gapWidth:3}}],
      upperLabel:{show:true,height:24,color:css("--ink"),fontWeight:700},
      label:{show:true,color:"#0a0c12",fontWeight:700,fontSize:13,formatter:p=>p.name+"\n"+fu("hours",p.value),overflow:"truncate"},
      itemStyle:{borderRadius:10},data}]},true);
  charts.tree.off("click");
  charts.tree.on("click",p=>{if(p.data&&p.data.id){sel=p.data.id;drill();$("#drill").scrollIntoView({behavior:RM?"auto":"smooth",block:"nearest"})}});
}

function drill(){
  const f=fById()[sel]||D.findings.slice().sort((a,b)=>b.est_hours-a.est_hours)[0];
  if(!f){$("#drill").innerHTML=`<div class="hint">${ic("hourglass")}</div>`;return}
  sel=f.id;
  const chs=D.changes.filter(c=>c.finding_ids.includes(f.id));
  $("#drill").innerHTML=`<div class="dtitle">${ic(f.icon&&P[f.icon]?f.icon:CATI[f.category])}<span>${esc(f.label)}</span><span class="pill" style="margin-left:auto">${ic(HW[f.harness]||"both")} ${esc(f.harness)}</span></div>
  <div class="dstats">${[["clock","time",fu("hours",f.est_hours)],["coin","money",fmt("usd",f.est_usd)],["tokens","tokens",fmt("tokens",f.est_tokens)],["effort","effort",fmt("actions",f.calls)]].map(([i,a,v])=>`<div class="ds mono" style="--a:var(--${a})">${ic(i)}${v}</div>`).join("")}</div>
  <div id="dArea" class="chart"></div><div id="dTop" class="chart"></div>
  <div class="chips">${chs.map(c=>`<span class="chip ${esc(c.status)}" title="${esc(c.reason||c.targets.join(", "))}">${ic(c.mechanism)}<span class="dot ${esc(c.risk||"none")}"></span>${esc(c.label)}${c.status==="applied"?ic("ok"):c.status==="proposed"?ic("circle"):`<small class="s-${esc(c.status)}">${esc(stLabel(c.status))}</small>`}${canUndo(c)?`<button data-undo="${esc(c.id)}" title="undo" aria-label="undo ${esc(c.label)}">${ic("undo")}</button>`:""}</span>`).join("")||`<span class="hint" style="height:auto">no change proposed</span>`}</div>`;
  const col=catCol(f.category),ax={axisLine:{show:false},axisTick:{show:false}};
  ["dArea","dTop"].forEach(i=>{if(charts[i]){charts[i].dispose();delete charts[i]}});
  charts.dArea=echarts.init($("#dArea"));charts.dTop=echarts.init($("#dTop"));
  const dd=denseDaily(f.daily||[]);
  charts.dArea.setOption({grid:{left:6,right:6,top:10,bottom:20},tooltip:{trigger:"axis",...tip()},
    xAxis:{type:"category",data:dd.map(d=>d.date.slice(5)),...ax,axisLabel:{...txt(),interval:Math.floor(dd.length/4)}},yAxis:{type:"value",show:false},
    series:[{type:"line",smooth:true,showSymbol:false,data:dd.map(d=>d.value),lineStyle:{color:col,width:3},areaStyle:{color:new echarts.graphic.LinearGradient(0,0,0,1,[{offset:0,color:col+"aa"},{offset:1,color:col+"05"}])}}]});
  const tp=(f.top||[]).slice().reverse();
  charts.dTop.setOption({grid:{left:6,right:44,top:4,bottom:4,containLabel:true},tooltip:tip(),
    xAxis:{type:"value",show:false},yAxis:{type:"category",data:tp.map(t=>t.label),...ax,axisLabel:{...txt(),width:110,overflow:"truncate"}},
    series:[{type:"bar",data:tp.map(t=>t.value),barWidth:14,itemStyle:{borderRadius:7,color:col},label:{show:true,position:"right",color:css("--ink"),formatter:p=>fmt("actions",p.value)}}]});
}

const STI={applied:"ok",reverted:"undo",failed:"x",manual:"hand",conflict:"x"};
function stBadge(c){const why=c.reason?` title="${esc(c.reason)}"`:"";return `<span class="st s-${esc(c.status)}"${why}>${c.status==="applied"?ic("ok"):ic(STI[c.status]&&P[STI[c.status]]?STI[c.status]:"circle")}${esc(stLabel(c.status))}</span>`}
function cardsHtml(){
  return D.changes.map(c=>`<div class="cc ${esc(c.status)}" title="${esc(c.reason||c.targets.join(", "))}"><div class="t">${ic(c.mechanism)}<span class="dot ${esc(c.risk||"none")}"></span>${stBadge(c)}</div><div class="lbl">${esc(c.label)}</div>
   ${c.reason?`<div class="why">${esc(c.reason)}</div>`:""}${c.why?`<div class="wy">${esc(c.why)}</div>`:""}
   <div class="sv mono">${neg(c)?`<span style="color:var(--mute)">Setup &middot; no measured saving</span>`:`<span style="color:var(--time)">${ic("clock")}${fu("hours",c.saving.hours)}</span><span style="color:var(--money)">${ic("coin")}${fmt("usd",c.saving.usd)}</span>`}${canUndo(c)?`<button class="ub" data-undo="${esc(c.id)}" title="undo ${esc(c.label)}" aria-label="undo ${esc(c.label)}">${ic("undo")}Undo</button>`:""}</div></div>`).join("");
}
function denseDaily(d){
  const m=new Map(d.map(x=>[x.date,x.value])),w=D.window||{},a=w.from||(d[0]&&d[0].date),b=w.to||(d.length&&d[d.length-1].date);
  if(!a||!b||a>b)return d;
  const out=[];for(let t=Date.parse(a+"T00:00:00Z"),e=Date.parse(b+"T00:00:00Z");t<=e&&out.length<800;t+=864e5){const k=new Date(t).toISOString().slice(0,10);out.push({date:k,value:m.get(k)||0})}
  return out;
}
function calendar(){
  const el=$("#cal");
  el.innerHTML=D.harnesses.map(h=>`<div class="cal-h" style="color:var(--${h.id==="claude"?"claude":"codex"})">${ic(h.id==="claude"?"spark":"git")}${h.id==="claude"?"Claude Code":"Codex"}</div><div class="chart" id="cal_${h.id}"></div>`).join("");
  D.harnesses.forEach(h=>{
    const d=(h.daily||[]),mx=Math.max(1,...d.map(x=>x.calls)),col=css("--"+(h.id==="claude"?"claude":"codex"));
    chart("cal_"+h.id).setOption({tooltip:{...tip(),formatter:p=>p.value[0]+"<br><b>"+nf.format(p.value[1])+"</b>"},
      visualMap:{show:false,min:0,max:mx,inRange:{color:[css("--ghost"),col]}},
      calendar:{top:34,left:6,right:6,bottom:2,cellSize:["auto",14],range:[D.window.from,D.window.to],itemStyle:{borderWidth:3,borderColor:css("--card"),color:css("--ghost")},splitLine:{show:false},yearLabel:{show:false},dayLabel:{show:false},monthLabel:{color:css("--mute"),nameMap:"en"}},
      series:[{type:"heatmap",coordinateSystem:"calendar",data:d.map(x=>[x.date,x.calls]),itemStyle:{borderRadius:3}}]},true);
  });
}

function facts(){
  const p=D.parity||{},b=(ok,i,t)=>`<div class="bdw"><div class="bd ${ok?"ok":"no"}">${ic(i)}<em>${ic(ok?"ok":"neq")}</em></div>${t}</div>`;
  $("#parity").innerHTML=b(p.rules_same,"rule","rules")+b(p.hooks_same,"hook","hooks")+b(p.mcp_same,"mcp","mcp")+
   `<div style="display:flex;flex-direction:column;gap:10px"><div class="cnt cl" title="only Claude Code">${ic("skill")}${(p.skills_only_claude||[]).length}<small>only Claude Code</small></div><div class="cnt cx" title="only Codex">${ic("skill")}${(p.skills_only_codex||[]).length}<small>only Codex</small></div></div>`;
  const c=D.context||{},base=c.claude_base_tokens||0,user=c.claude_user_tokens||0,cx=Math.round((c.codex_agents_md_bytes||0)/4);
  chart("ctx").setOption({animationDuration:1000,tooltip:tip(),
    series:[{type:"pie",radius:["62%","86%"],center:["32%","54%"],startAngle:210,padAngle:3,itemStyle:{borderRadius:8},label:{show:false},
      data:[{name:"claude base",value:base,itemStyle:{color:css("--ghost")}},{name:"claude user",value:user,itemStyle:{color:css("--claude")}}]},
     {type:"pie",radius:["0%","0%"],center:["32%","54%"],silent:true,label:{show:true,position:"center",formatter:`{n|${fmt("tokens",base+user)}}\n{s|Claude Code}`,rich:{n:{fontSize:26,fontWeight:700,color:css("--ink")},s:{fontSize:11,color:css("--mute"),lineHeight:16}}},data:[{value:1,itemStyle:{color:"transparent"}}]},
     {type:"pie",radius:["38%","60%"],center:["78%","54%"],startAngle:210,padAngle:3,itemStyle:{borderRadius:8},label:{show:false},
      data:[{name:"codex AGENTS.md",value:cx||1,itemStyle:{color:css("--codex")}}]},
     {type:"pie",radius:["0%","0%"],center:["78%","54%"],silent:true,label:{show:true,position:"center",formatter:`{n|${fmt("tokens",cx)}}\n{s|Codex}`,rich:{n:{fontSize:16,fontWeight:700,color:css("--ink")},s:{fontSize:11,color:css("--mute"),lineHeight:14}}},data:[{value:1,itemStyle:{color:"transparent"}}]}]},true);
}

/* ---------- proceed / undo ---------- */
function proposed(){return D.changes.filter(c=>c.status==="proposed"||c.status==="reverted")}
function proceedBar(){
  const ps=proposed(),s={hours:0,usd:0,tokens:0,actions:0};
  const kn={hours:0,usd:0,tokens:0,actions:0};
  ps.forEach(c=>AX.forEach(([k])=>{if(c.saving[k]!=null){s[k]+=c.saving[k];kn[k]++}}));
  AX.forEach(([k])=>{if(!kn[k])s[k]=null});
  const dis=!TOKEN||!ps.length;
  const bar=$("#pbar");bar.hidden=cur!=="report";
  const ap=D.changes.filter(canUndo).length;
  bar.innerHTML=`<div class="pin"><div class="sav mono">${quiet()?`<span class="wl">Nothing measurable to fix yet</span>`:`<span class="wl">Waiting</span>${AX.map(([k,a,i])=>`<span style="color:var(--${a})">${ic(i)}${s[k]==null?"":"\u2212"}${fu(k,s[k])}</span>`).join("")}`}</div>
   <button class="btn" id="go" aria-disabled="${dis}" ${dis?`title="${TOKEN?"nothing to apply":"open via the local server to apply"}"`:""}>${TOKEN?ic("rocket"):ic("lock")}Review<span class="n">${ps.length}</span></button>${ap?`<button class="btn alt" id="uall" title="undo all applied changes, newest first" aria-label="undo all">${ic("undo")}Undo all<span class="n">${ap}</span></button>`:""}</div>`;
  const ua=$("#uall");if(ua)ua.onclick=()=>post("/api/undo-all",{});
  $("#go").onclick=()=>{if(!dis)openSheet(ps)};
}
function openSheet(ps){
  const dlg=$("#sheet");
  dlg.innerHTML=`<div class="lst">${ps.map(c=>`<label class="li"><input type="checkbox"${c.status==="reverted"?"":" checked"} value="${esc(c.id)}">${ic(c.mechanism)}<span class="lbl">${esc(c.label)}${c.status==="reverted"?` <small>(${stLabel(c.status)})</small>`:""}</span><span class="sv mono"><span class="dot ${esc(c.risk||"none")}"></span><span style="color:var(--time)">${neg(c)?"Setup":fu("hours",c.saving.hours)}</span></span></label>`).join("")}</div>
   <div class="acts"><button class="btn sm alt" id="no" aria-label="cancel">${ic("x")}</button><button class="btn sm" id="yes" aria-label="apply">${ic("ok")}Apply<span class="n" id="yn">${ps.filter(c=>c.status!=="reverted").length}</span></button></div>`;
  dlg.showModal();
  const upd=()=>{const n=dlg.querySelectorAll("input:checked").length;$("#yn").textContent=n;$("#yes").setAttribute("aria-disabled",n?"false":"true")};
  dlg.querySelectorAll("input").forEach(i=>i.onchange=upd);
  $("#no").onclick=()=>dlg.close();
  $("#yes").onclick=async()=>{const ids=[...dlg.querySelectorAll("input:checked")].map(i=>i.value);if(!ids.length)return;dlg.close();await post("/api/apply",{ids})};
}
function toast(kind,i,msg){const t=document.createElement("div");t.className="toast "+kind;t.innerHTML=ic(i)+(msg?esc(msg):"");document.body.appendChild(t);setTimeout(()=>t.remove(),5200)}
async function post(url,body){
  try{
    const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-Retrospect-Token":TOKEN},body:JSON.stringify(body)});
    const j=await r.json().catch(()=>({}));
    const rep=j.report;
    if(rep&&rep.metrics){prev=D;D=rep;paint()}
    else if(!r.ok)throw new Error(r.status);
    const bad=(j.results||[]).filter(x=>!x.ok);
    if(bad.length){const b=bad[0];toast("err","x",`${bad.length} ${b.status||"failed"}: ${b.id}${b.reason?" - "+b.reason.slice(0,80):""}${b.blocking&&b.blocking.length?" (undo first: "+b.blocking.join(", ")+")":""}`)}
    else if(!r.ok)throw new Error(r.status);
    else toast("ok","ok");
  }catch(e){toast("err","x")}
}
async function postRaw(url,body){
  const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-Retrospect-Token":TOKEN},body:JSON.stringify(body)});
  if(!r.ok)throw new Error(r.status);
  return r.json();
}

/* ---------- shell: tabs, mode, theme ---------- */
const TABS=[["report","Report","chart"],["diary","Diary","cal"],["themes","Themes","palette"],["share","Share","share"],["magic","Magic Create","wand"]];
const THEMES=[["auto","Auto"],["nord","Nord"],["solarized","Solarized"],["cyberpunk","Cyberpunk"]];
function isDark(){return matchMedia("(prefers-color-scheme: dark)").matches?document.documentElement.dataset.mode!=="light":document.documentElement.dataset.mode==="dark"}
function effDark(){return getComputedStyle(document.documentElement).colorScheme.split(" ").pop()==="dark"&&(document.documentElement.dataset.mode?document.documentElement.dataset.mode==="dark":matchMedia("(prefers-color-scheme: dark)").matches)||(!!document.documentElement.dataset.theme)}
function setMode(m){const r=document.documentElement;if(m)r.dataset.mode=m;else delete r.dataset.mode;if(m)store.set("cc-mode",m);modeBtn();paint()}
function setTheme(t){const r=document.documentElement;if(t&&t!=="auto")r.dataset.theme=t;else delete r.dataset.theme;store.set("cc-theme",t||"auto");modeBtn();paint()}
function modeBtn(){const d=effDark();$("#mode").innerHTML=ic(d?"sun":"moon")+(d?"Light":"Dark")}
function tabs(){
  $("#tabs").innerHTML=TABS.map(([id,l,i])=>`<button class="tab" role="tab" id="t-${id}" aria-controls="p-${id}" aria-selected="${id===cur}" data-tab="${id}">${ic(i)}${l}</button>`).join("");
  TABS.forEach(([id])=>{$("#p-"+id).hidden=id!==cur});
}
function go(id){if(!TABS.some(t=>t[0]===id))id="report";cur=id;tabs();proceedBar();R.render(id);requestAnimationFrame(()=>Object.values(charts).forEach(c=>c&&c.resize&&c.resize()))}

function paint(){
  head("#h-duel","both","Claude Code vs Codex");head("#h-tree","clock","Where time goes");head("#h-flow","rocket","Changes");head("#h-cal","cal","Activity");head("#h-setup","gear","Setup");
  $("#win").textContent=D.window.from+" → "+D.window.to;
  if(cur==="report"){verdict();hero();duel();tree();drill();$("#cards").innerHTML=cardsHtml();calendar();facts()}
  proceedBar();
  if(cur!=="report")R.render(cur);
  prev=null;
}

const R=window.RT={$,ic,esc,fmt,fu,css,clr,P,AX,CATI,CATK,TOKEN,store,toast,postRaw,tip,txt,
  get D(){return D},get prev(){return prev},tabs:{},
  render(id){if(id!=="report"&&R.tabs[id])R.tabs[id]($("#p-"+id))},
  start(){
    const m=store.get("cc-mode"),t=store.get("cc-theme");
    if(m==="light"||m==="dark")document.documentElement.dataset.mode=m;
    if(t&&t!=="auto"&&THEMES.some(x=>x[0]===t))document.documentElement.dataset.theme=t;
    document.addEventListener("click",e=>{
      const u=e.target.closest("[data-undo]");if(u)post("/api/undo",{id:u.dataset.undo});
      const tb=e.target.closest("[data-tab]");if(tb){location.hash=tb.dataset.tab}
    });
    $("#tabs").addEventListener("keydown",e=>{
      const i=TABS.findIndex(t=>t[0]===cur),d=e.key==="ArrowRight"?1:e.key==="ArrowLeft"?-1:0;
      if(d){location.hash=TABS[(i+d+TABS.length)%TABS.length][0];setTimeout(()=>{const b=$("#t-"+cur);b&&b.focus()},0)}
    });
    $("#mode").onclick=()=>{
      const r=document.documentElement;if(r.dataset.theme){delete r.dataset.theme;store.set("cc-theme","auto")}
      setMode(effDark()?"light":"dark");
    };
    addEventListener("hashchange",()=>go(location.hash.slice(1)));
    addEventListener("resize",()=>{Object.values(charts).forEach(c=>c&&c.resize&&c.resize())});
    matchMedia("(prefers-color-scheme: dark)").addEventListener("change",()=>{modeBtn();paint()});
    cur=location.hash.slice(1)||"report";if(!TABS.some(x=>x[0]===cur))cur="report";
    tabs();modeBtn();paint();
  },
  setTheme,setMode,THEMES,get theme(){return document.documentElement.dataset.theme||"auto"},
  get mode(){return document.documentElement.dataset.mode||"auto"},repaint:paint
};
})();
