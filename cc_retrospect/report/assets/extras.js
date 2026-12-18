/* Diary, Themes, Share, Magic Create tabs. Reads RT.D.extras (optional, additive). Offline only. */
(function(){
"use strict";
const R=window.RT,{$,ic,esc,fmt,fu,css,store,toast}=R;
const ex=()=>(R.D.extras&&R.D.extras.diary)||null;
const pad=n=>String(n).padStart(2,"0");
const TIERS=["calm","active","heavy","spike"];
const dl=(name,mime,data)=>{const a=document.createElement("a");a.href=typeof data==="string"?"data:"+mime+";charset=utf-8,"+encodeURIComponent(data):URL.createObjectURL(data);a.download=name;a.click()};
const copy=async t=>{try{await navigator.clipboard.writeText(t);toast("ok","ok","Copied")}catch(e){toast("err","x")}};
const empty=(el,t)=>{el.innerHTML=`<div class="panel"><div class="note">${esc(t)}</div></div>`};

/* ---------- Diary ---------- */
const dst={month:null,day:null,project:"",tier:"",frus:false};
function monthsOf(days){return [...new Set(Object.keys(days).map(k=>k.slice(0,7)))].sort()}
function level(d){const i=TIERS.indexOf(d.cost_tier);return i<0?0:i+1}
function dayPass(d){
  if(dst.tier&&d.cost_tier!==dst.tier)return false;
  if(dst.frus&&!(d.frustrations>0))return false;
  if(dst.project&&!(d.top_projects||[]).some(p=>p[0]===dst.project))return false;
  return true;
}
function diary(el){
  const X=ex();
  if(!X||!X.days||!Object.keys(X.days).length){empty(el,"No daily history in this report.");return}
  const ms=monthsOf(X.days);
  if(!dst.month||!ms.includes(dst.month))dst.month=ms[ms.length-1];
  const projs=[...new Set(Object.values(X.days).flatMap(d=>(d.top_projects||[]).map(p=>p[0])))].sort();
  el.innerHTML=`<div class="tools">
    <select id="dm" aria-label="Month">${ms.map(m=>`<option ${m===dst.month?"selected":""}>${m}</option>`).join("")}</select>
    <select id="dp" aria-label="Project"><option value="">All projects</option>${projs.map(p=>`<option ${p===dst.project?"selected":""}>${esc(p)}</option>`).join("")}</select>
    ${TIERS.map(t=>`<button class="chipb" data-tier="${t}" aria-pressed="${dst.tier===t}">${t}</button>`).join("")}
    <button class="chipb" id="df" aria-pressed="${dst.frus}">frustrated</button></div>
  <div class="dsplit"><div class="panel"><div class="mgrid" id="mg"></div><div class="note" id="mh"></div></div><div class="panel" id="dd"></div></div>`;
  const [y,m]=dst.month.split("-").map(Number),first=(new Date(y,m-1,1).getDay()+6)%7,n=new Date(y,m,0).getDate();
  let h=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"].map(d=>`<div class="dh">${d}</div>`).join("")+`<span class="dc blank"></span>`.repeat(first);
  for(let d=1;d<=n;d++){
    const k=`${dst.month}-${pad(d)}`,v=X.days[k];
    h+=v?`<button class="dc l${level(v)}${dayPass(v)?"":" off"}" data-day="${k}" aria-pressed="${dst.day===k}" aria-label="${k} ${esc(v.cost_tier||"")}"><b>${d}</b><span>${fmt("usd",v.cost)}</span></button>`
        :`<span class="dc off"><b>${d}</b></span>`;
  }
  $("#mg").innerHTML=h;
  const mo=(X.months||{})[dst.month];$("#mh").textContent=mo?mo.headline||"":"";
  detail(X);
  el.querySelector("#dm").onchange=e=>{dst.month=e.target.value;dst.day=null;diary(el)};
  el.querySelector("#dp").onchange=e=>{dst.project=e.target.value;diary(el)};
  el.querySelectorAll("[data-tier]").forEach(b=>b.onclick=()=>{dst.tier=dst.tier===b.dataset.tier?"":b.dataset.tier;diary(el)});
  el.querySelector("#df").onclick=()=>{dst.frus=!dst.frus;diary(el)};
  el.querySelectorAll("[data-day]").forEach(b=>b.onclick=()=>{dst.day=b.dataset.day;diary(el)});
}
function detail(X){
  const el=$("#dd"),d=X.days[dst.day];
  if(!d){el.innerHTML=`<div class="note">Pick a day.</div>`;return}
  const li=a=>(a||[]).map(x=>Array.isArray(x)?`${esc(x[0])} (${x[1]})`:esc(x)).join(", ");
  el.innerHTML=`<div class="note h">${esc(dst.day)}${d.headline?" · "+esc(d.headline):""}</div>
  <div class="metrics"><div>${fmt("usd",d.cost)}<small>cost</small></div><div>${fmt("n",d.session_count)}<small>sessions</small></div><div>${fu("hours",(d.duration_minutes||0)/60)}<small>time</small></div><div>${fmt("n",d.messages)}<small>messages</small></div><div>${fmt("n",d.frustrations)}<small>frustrations</small></div></div>
  ${d.top_projects&&d.top_projects.length?`<div class="note">Projects: ${li(d.top_projects)}</div>`:""}
  ${d.top_models&&d.top_models.length?`<div class="note">Models: ${li(d.top_models)}</div>`:""}
  ${d.top_tools&&d.top_tools.length?`<div class="note">Tools: ${li(d.top_tools)}</div>`:""}
  ${(d.notes||[]).map(t=>`<div class="note">${esc(t)}</div>`).join("")}
  ${(d.sessions||[]).length?`<div class="trail">${d.sessions.map(s=>`<div><span class="g">${esc(s.grade||"")}</span>${esc(s.project||"")}<span class="s">${esc(s.time||"")} · ${fmt("usd",s.cost)}</span></div>`).join("")}</div>`:""}
  ${d.share_text?`<div class="row2"><button class="btn sm alt" id="dcp" type="button">${ic("copy")}Copy summary</button></div>`:""}`;
  const b=$("#dcp");if(b)b.onclick=()=>copy(d.share_text);
}
R.tabs.diary=diary;

/* ---------- Themes ---------- */
const TH=[["auto","Auto"],["light","Light"],["dark","Dark"],["nord","Nord"],["solarized","Solarized"],["cyberpunk","Cyberpunk"]];
function themes(el){
  const cur=R.theme!=="auto"?R.theme:(R.mode!=="auto"?R.mode:"auto");
  el.innerHTML=`<div class="themes">${TH.map(([id,l])=>`<button class="th" data-th="${id}" aria-pressed="${id===cur}">${esc(l)}<span class="sw" data-sw="${id}"><i></i><i></i><i></i><i></i></span></button>`).join("")}</div>`;
  /* swatches: preview by applying the theme to the swatch element itself */
  el.querySelectorAll(".sw").forEach(s=>{
    const id=s.dataset.sw,sc=s.parentNode;
    if(id==="nord"||id==="solarized"||id==="cyberpunk")sc.dataset.theme=id;else if(id==="light"||id==="dark")sc.dataset.mode=id;
    const v=["--time","--money","--tokens","--effort"];s.querySelectorAll("i").forEach((i,k)=>i.style.background=`var(${v[k]})`);
  });
  el.querySelectorAll("[data-th]").forEach(b=>b.onclick=()=>{
    const id=b.dataset.th;
    if(id==="light"||id==="dark"){R.setTheme("auto");R.setMode(id)}
    else if(id==="auto"){R.setTheme("auto");document.documentElement.removeAttribute("data-mode");store.set("cc-mode","auto");R.repaint()}
    else R.setTheme(id);
  });
}
R.tabs.themes=themes;

/* ---------- Share card: canvas 2D, offline ---------- */
function shareText(){
  const m=R.D.metrics,w=R.D.window;
  return `cc-retrospect ${w.from} to ${w.to}: ${fu("hours",m.hours.before)} to ${fu("hours",m.hours.after)}, ${fmt("usd",m.usd.before)} to ${fmt("usd",m.usd.after)}, ${fmt("tokens",m.tokens.before)} to ${fmt("tokens",m.tokens.after)} tokens.`;
}
function drawCard(cv){
  const W=1080,H=1080,c=cv.getContext("2d"),m=R.D.metrics;cv.width=W;cv.height=H;
  c.fillStyle=css("--bg");c.fillRect(0,0,W,H);
  c.fillStyle=css("--card");c.beginPath();c.roundRect(48,48,W-96,H-96,40);c.fill();
  c.fillStyle=css("--ink");c.font="700 52px system-ui,sans-serif";c.fillText("cc-retrospect",96,150);
  c.fillStyle=css("--mute");c.font="500 30px system-ui,sans-serif";c.fillText(R.D.window.from+" to "+R.D.window.to,96,200);
  R.AX.forEach(([k,a],i)=>{
    const x=96+(i%2)*470,y=290+Math.floor(i/2)*330,mk=m[k],col=css("--"+a);
    c.fillStyle=css("--bg2");c.beginPath();c.roundRect(x,y,430,290,28);c.fill();
    c.fillStyle=col;c.font="800 30px system-ui,sans-serif";c.fillText((k==="usd"?"money":k==="actions"?"effort":k==="hours"?"time":k).toUpperCase(),x+28,y+56);
    c.fillStyle=css("--ink");c.font="800 96px system-ui,sans-serif";c.fillText(fu(k,mk.after),x+28,y+160);
    c.fillStyle=css("--mute");c.font="500 28px system-ui,sans-serif";c.fillText("was "+fu(k,mk.before),x+28,y+206);
    const bw=374,f=mk.before>0?Math.max(0,Math.min(1,mk.after/mk.before)):1;
    c.fillStyle=css("--line");c.beginPath();c.roundRect(x+28,y+232,bw,16,8);c.fill();
    c.fillStyle=col;c.beginPath();c.roundRect(x+28,y+232,Math.max(16,bw*f),16,8);c.fill();
  });
  c.fillStyle=css("--mute");c.font="500 26px system-ui,sans-serif";c.fillText("Generated locally. No data left this machine.",96,H-96);
}
function share(el){
  el.innerHTML=`<div class="cardwrap"><canvas id="shcan" width="1080" height="1080" role="img" aria-label="Share card"></canvas>
  <div><div class="note h">Share card</div><pre class="out" id="sht"></pre>
  <div class="row2"><button class="btn sm" id="shd" type="button">${ic("save")}Download PNG</button><button class="btn sm alt" id="shc" type="button">${ic("copy")}Copy text</button></div></div></div>`;
  const cv=$("#shcan");drawCard(cv);$("#sht").textContent=shareText();
  $("#shd").onclick=()=>cv.toBlob(b=>b&&dl("cc-retrospect.png","image/png",b));
  $("#shc").onclick=()=>copy(shareText());
}
R.tabs.share=share;

/* ---------- Magic Create: offline prompt builder, optional server hook ---------- */
const mst={sel:new Set(),prompt:"",scope:"project"};
function magic(el){
  const X=ex(),projs=X&&X.days?[...new Set(Object.values(X.days).flatMap(d=>(d.top_projects||[]).map(p=>p[0])))].sort():[];
  const top=R.D.findings.slice().sort((a,b)=>b.est_hours-a.est_hours).slice(0,3).map(f=>f.label);
  el.innerHTML=`<div class="panel"><div class="note h">Describe a repeated task to turn into a script</div>
  <textarea class="fld" id="mp" placeholder="e.g. run tests, then summarise failures" aria-label="Task description">${esc(mst.prompt)}</textarea>
  <div class="row2"><select class="fld" id="ms" aria-label="Scope"><option value="project">This project</option><option value="global">Everywhere</option></select></div>
  ${projs.length?`<div class="chips" id="mc">${projs.map(p=>`<button class="chipb" data-p="${esc(p)}" aria-pressed="${mst.sel.has(p)}">${esc(p)}</button>`).join("")}</div>`:""}
  <div class="row2"><button class="btn sm" id="mb" type="button">${ic("wand")}Build prompt</button></div>
  <pre class="out" id="mo" hidden></pre>
  <div class="row2" id="mact" hidden><button class="btn sm alt" id="mcp" type="button">${ic("copy")}Copy</button><button class="btn sm alt" id="msv" type="button">${ic("save")}Download</button></div></div>`;
  $("#ms").value=mst.scope;
  el.querySelectorAll("[data-p]").forEach(b=>b.onclick=()=>{const p=b.dataset.p;mst.sel.has(p)?mst.sel.delete(p):mst.sel.add(p);b.setAttribute("aria-pressed",mst.sel.has(p))});
  const build=()=>{
    mst.prompt=$("#mp").value.trim();mst.scope=$("#ms").value;
    const t=`Write a small, deterministic shell script that automates this task:\n${mst.prompt||"(describe the task)"}\n\nScope: ${mst.scope==="global"?"any project":"the current project"}.${mst.sel.size?"\nProjects: "+[...mst.sel].join(", ")+".":""}${top.length?"\nContext: my most wasteful patterns are "+top.join(", ")+".":""}\nRules: idempotent, no network, no secrets, print what it will do before doing it, exit non-zero on failure.`;
    const o=$("#mo");o.textContent=t;o.hidden=false;$("#mact").hidden=false;return t;
  };
  $("#mb").onclick=build;
  $("#mcp").onclick=()=>copy(build());
  $("#msv").onclick=()=>dl("magic-prompt.txt","text/plain",build());
}
R.tabs.magic=magic;

R.start();
})();
