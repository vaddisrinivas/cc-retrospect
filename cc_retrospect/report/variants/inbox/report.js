"use strict";
/* Inbox variant. Data in, DOM out; state is D, sel, cur, openId. */
const $=s=>document.querySelector(s);
const meta=document.querySelector('meta[name="retrospect-token"]');
const PH="{"+"{TOKEN}"+"}"; const TOKEN = meta.content && meta.content!==PH ? meta.content : "";
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let D=JSON.parse(document.getElementById("data").textContent);
let sel=new Set(), seen=new Set(), cur=0, openId=null, busy=false, lastFocus=null;

/* ---------- formatting: unknown is "Unknown", never 0 or NaN ---------- */
/* Precision rule: hours always show one decimal, so a total and its parts (applied + waiting) always add up on screen. */
const num=v=>typeof v==="number"&&isFinite(v)?v:null;
const UNK="Unknown";
const fh=v=>{v=num(v);return v===null?UNK:Math.abs(v)<1e-9?"0 h":Math.abs(v)<.05?"<0.1 h":v.toFixed(1)+" h"}; // 0 and tiny values never print as "0.0 h"
const fu=v=>{v=num(v);return v===null?UNK:"$"+Math.round(v).toLocaleString("en-US")};
const ft=v=>{v=num(v);if(v===null)return UNK;const a=Math.abs(v);return a>=1e6?(v/1e6).toFixed(1)+"M":a>=1e3?Math.round(v/1e3)+"k":String(Math.round(v))};
const fn=v=>num(v)===null?UNK:Math.round(v).toLocaleString("en-US");
const sum=(xs,f)=>xs.reduce((a,x)=>a+(num(f(x))||0),0);
const H=c=>num(c.saving&&c.saving.hours);
/* Negligible saving: hours < 0.05, tokens < 1000, usd < 0.01 (unknown stays unknown). If every fix is negligible the report is "quiet". */
const neg=c=>{const s=c.saving||{},h=num(s.hours);return h!==null&&h<.05&&!(num(s.tokens)>=1e3)&&!(num(s.usd)>=.01)};
const quiet=()=>{const ch=D.changes||[];return ch.length>0&&ch.every(neg)};
const RN={none:0,low:1,medium:2,high:3};
const byRisk=(a,b)=>(RN[a.risk]??9)-(RN[b.risk]??9)||String(a.label).localeCompare(String(b.label));

/* ---------- storage / theme ---------- */
const store={get(k){try{return localStorage.getItem(k)}catch(e){return null}},set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
const isDark=()=>{const t=document.documentElement.dataset.theme;return t?t==="dark":matchMedia("(prefers-color-scheme:dark)").matches};
function themeBtn(){const d=isDark();$("#themeBtn").innerHTML=d?IC.sun:IC.moon;$("#themeBtn").setAttribute("aria-label",d?"Switch to light mode":"Switch to dark mode")}
const saved=store.get("cc-inbox-theme"); if(saved==="light"||saved==="dark")document.documentElement.dataset.theme=saved;

const IC={
  check:'<svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M2.5 6.2l2.4 2.4 4.6-5"/></svg>',
  undo:'<svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><path d="M3 5h4.5a2 2 0 010 4H5M3 5l2-2M3 5l2 2"/></svg>',
  x:'<svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M3 3l6 6M9 3l-6 6"/></svg>',
  bang:'<svg viewBox="0 0 12 12" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"><path d="M6 2.5v4M6 9v.2"/></svg>',
  sun:'<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round"><circle cx="8" cy="8" r="3"/><path d="M8 1.5v1.6M8 12.9v1.6M1.5 8h1.6M12.9 8h1.6M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1"/></svg>',
  moon:'<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"><path d="M13 9.5A5.5 5.5 0 016.5 3a5.5 5.5 0 106.5 6.5z"/></svg>',
  close:'<svg viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"><path d="M4 4l8 8M12 4l-8 8"/></svg>'
};

/* ---------- derived state ---------- */
const SELECTABLE=c=>c.status==="proposed"||c.status==="reverted";
const canUndo=c=>c.status==="applied"&&c.undoable===true&&!!TOKEN;
const byHours=(a,b)=>(H(b)??-1)-(H(a)??-1);
const rk=()=>quiet()?byRisk:(a,b)=>byHours(a,b)||byRisk(a,b);
function groups(){
  const ch=D.changes||[];
  return [
    {key:"rec",title:"Recommended",items:ch.filter(SELECTABLE).sort((a,b)=>(a.status==="reverted")-(b.status==="reverted")||rk()(a,b))},
    {key:"app",title:"Applied",items:ch.filter(c=>c.status==="applied").sort(rk())},
    {key:"need",title:"Needs you",items:ch.filter(c=>["failed","manual","conflict"].includes(c.status)).sort(rk())}
  ].filter(g=>g.items.length);
}
const rowsFlat=()=>groups().flatMap(g=>g.items);
const find=id=>(D.changes||[]).find(c=>c.id===id);
const AUTO=c=>c.risk==="low"||c.risk==="none"; // medium/high (e.g. deny-mode escalations) are never ticked by default
function syncSel(){
  const ids=new Set((D.changes||[]).filter(SELECTABLE).map(c=>c.id));
  for(const c of D.changes||[]){ // new proposals start ticked only if low/no risk; undone ones start unticked
    if(!seen.has(c.id)){seen.add(c.id);if(c.status==="proposed"&&AUTO(c))sel.add(c.id)}
  }
  sel=new Set([...sel].filter(id=>ids.has(id)));
}
const findingsOf=c=>(c.finding_ids||[]).map(i=>(D.findings||[]).find(f=>f.id===i)).filter(Boolean);
function series(c){ // 30-day series summed over the linked findings
  const m=new Map();
  for(const f of findingsOf(c))for(const p of f.daily||[]){const v=num(p.value);if(v!==null)m.set(p.date,(m.get(p.date)||0)+v)}
  return [...m.entries()].sort((a,b)=>a[0]<b[0]?-1:1);
}
function spark(pts,w,h,cls){
  if(pts.length<2)return `<span class="spark mute" aria-hidden="true"></span>`;
  const vs=pts.map(p=>p[1]),mx=Math.max(...vs,1e-9),p=2;
  const xy=vs.map((v,i)=>[p+i*(w-2*p)/(vs.length-1),h-p-(v/mx)*(h-2*p)]);
  const d=xy.map((q,i)=>(i?"L":"M")+q[0].toFixed(1)+" "+q[1].toFixed(1)).join("");
  const l=xy[xy.length-1];
  return `<svg class="${cls}" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true"><path d="${d}L${l[0]} ${h}L${p} ${h}Z" fill="currentColor" opacity=".12"/><path d="${d}" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" vector-effect="non-scaling-stroke"/></svg>`;
}
const EVI={measured:"Measured",estimate:"Estimate",unverified:"Unverified"};
const RISK={none:"No risk",low:"Low risk",medium:"Medium risk",high:"High risk"};
const STAT={proposed:"Proposed",applied:"Applied",reverted:"Previously undone",failed:"Failed",manual:"Manual",conflict:"Conflict"};
const hs=c=>(Array.isArray(c.harness)?c.harness:[c.harness]).filter(Boolean).map(x=>x==="claude"?"Claude Code":x==="codex"?"Codex":esc(x)).join(" + ");
const MECH={hook:"A hook script runs around tool calls",rule:"A line in the agent's rules file",config:"An edit to a settings file",tool:"A tool-level guard",mcp:"An MCP server setting",skill:"A skill file"};
const EVTXT={measured:"Counted directly in your logs.",estimate:"Modelled from patterns in your logs. The real saving may differ.",unverified:"Not confirmed against your logs. Treat as a rough guess."};

/* ---------- strip ---------- */
function strip(){
  const ch=D.changes||[], all=sum(ch,H), app=sum(ch.filter(c=>c.status==="applied"),H), wait=all-app;
  const known=ch.some(c=>H(c)!==null), fk=x=>known?fh(x):UNK; // all-null savings read "Unknown", never 0.0 h
  const recs=groups().find(g=>g.key==="rec");
  const top=recs&&recs.items.find(c=>c.status==="proposed")||recs&&recs.items[0];
  let v;
  const nrec=recs?recs.items.length:0;
  if(quiet())v=`No big waste found in this window. ${nrec?`${nrec} setup ${nrec===1?"fix is":"fixes are"} ready to review.`:"Setup fixes are already applied."}`;
  else if(top)v=`${esc(top.label)} first${H(top)!==null&&!neg(top)?`: est. ${fh(H(top))} possible`:""}.`;
  else if(app>0)v=`All recommended fixes are in place.${known?` <span class="mute">Projected: about ${fh(app)} of agent time (estimate). The next report shows whether the waste actually dropped.</span>`:""}`;
  else v="Nothing worth fixing in this window.";
  const picked=ch.filter(c=>sel.has(c.id)), ph=sum(picked,H);
  const dflt=ch.filter(c=>c.status==="proposed"&&AUTO(c)).map(c=>c.id).sort().join();
  const isDef=[...sel].sort().join()===dflt;
  const dis=!TOKEN||!picked.length||busy;
  const has=k=>ch.some(c=>num(c.saving&&c.saving[k])!==null);
  const lo=k=>has(k)&&ch.some(c=>num(c.saving&&c.saving[k])===null)?"at least ":""; // partial sums say so
  const tk=has("tokens")?sum(ch,c=>c.saving&&c.saving.tokens):null, us=has("usd")?sum(ch,c=>c.saving&&c.saving.usd):null;
  $("#strip").innerHTML=`<div><h1 class="verdict">${v}</h1>
    ${quiet()?`<p class="sum mute">Nothing measurable to fix yet</p>`:`<p class="sum">est. <b>${fk(all)}</b> possible<span class="sep">=</span><b>${fk(app)}</b> applied (projected)<span class="sep">+</span><b>${fk(wait)}</b> waiting <span class="mute">· ${lo("tokens")}${ft(tk)} tokens · ${lo("usd")}${fu(us)}</span></p>`}
    <div class="meter"${quiet()?" hidden":""} role="img" aria-label="${fk(app)} applied of ${fk(all)} possible"><i class="a" style="width:${all?app/all*100:0}%"></i><i class="w" style="width:${all?wait/all*100:0}%"></i></div></div>
    <div class="cta"><button class="btn" id="applySel" ${dis?"disabled":""}>Apply ${picked.length} ${isDef?"recommended":"selected"}</button>
    <small>${picked.length?(quiet()?"setup changes, no measured saving":`est. ${fk(ph)} projected`):"nothing selected"}</small></div>`;
  $("#applySel").onclick=()=>post("/api/apply",{ids:[...sel]});
  $("#ro").hidden=!!TOKEN;
}

/* ---------- list ---------- */
function glyph(c){
  if(SELECTABLE(c)){const on=sel.has(c.id);
    return `<button class="gl" data-pick="${esc(c.id)}" role="checkbox" aria-checked="${on}" aria-label="Select ${esc(c.label)}" ${TOKEN?"":"disabled"}><span class="g ${on?"sel":""} ${c.status==="reverted"?"rev":""}">${on?IC.check:""}</span></button>`}
  const m={applied:["done",IC.check],failed:["bad",IC.x],manual:["warn",IC.bang],conflict:["warn",IC.bang]}[c.status]||["",""];
  return `<span class="gl" role="img" aria-label="${esc(STAT[c.status]||c.status)}"><span class="g ${m[0]}">${m[1]}</span></span>`;
}
function subline(c){
  const bits=[esc(c.mechanism||"change"),hs(c)];
  if(c.status==="reverted")bits.push("Previously undone");
  if(["failed","manual","conflict"].includes(c.status)){
    const why=c.reason?c.reason:c.status==="conflict"&&(c.blocking||[]).length?"undo first: "+c.blocking.join(", "):STAT[c.status];
    bits.push(`<span class="why">${c.status==="failed"?"Failed: ":""}${esc(why)}</span>`);
  }
  return bits.filter(Boolean).join(" · ")+`<span class="rk">${esc(RISK[c.risk]||"Risk unknown")}</span>`;
}
function actionBtn(c){
  if(SELECTABLE(c))return `<button class="btn sm line" data-apply="${esc(c.id)}" ${!TOKEN||busy?"disabled":""}>${"Apply"}</button>`;
  if(canUndo(c))return `<button class="btn sm line" data-undo="${esc(c.id)}" ${busy?"disabled":""}>Undo</button>`;
  if(c.status==="applied")return `<span class="tag">Applied</span>`;
  return "";
}
function row(c,i){
  const s=H(c), t=c.saving||{};
  return `<li class="row ${i===cur?"cur":""} ${c.id===openId?"open":""}" data-id="${esc(c.id)}">${glyph(c)}
  <button class="main" data-open="${esc(c.id)}" aria-label="${esc(c.label)}: ${s===null?UNK:neg(c)?"setup, no measured saving":fh(s)+" saving"}, ${esc(EVI[c.evidence]||"evidence unknown")}, ${esc(RISK[c.risk]||"risk unknown")}. Open details">
    <div><div class="lab">${esc(c.label)}</div><div class="sub">${subline(c)}</div>${c.why?`<div class="wy">${esc(c.why)}</div>`:""}</div>
    ${spark(series(c),88,24,"spark")}
    <div class="sv"><b>${s===null?UNK:neg(c)?"Setup":"−"+fh(s)}</b><span>${neg(c)?"No measured saving":`${ft(t.tokens)} · ${fu(t.usd)}`}</span></div>
    <span class="chip ${esc(c.evidence)}"><i></i>${esc(EVI[c.evidence]||UNK)}</span>
    <span class="dot ${esc(c.risk)}" title="${esc(RISK[c.risk]||"Risk unknown")}"></span>
  </button><div class="act">${actionBtn(c)}</div></li>`;
}
function list(){
  let i=0;const gs=groups();
  $("#list").innerHTML=gs.map(g=>{
    const hrs=sum(g.items,H);
    const kn=g.items.some(c=>H(c)!==null&&!neg(c));const extra=g.key==="app"&&TOKEN&&g.items.some(canUndo)?`<button class="link" id="undoAll">Undo all</button>`:"";
    return `<section class="grp" aria-labelledby="g-${g.key}"><header><h2 id="g-${g.key}">${g.title}</h2><span class="ct">${g.items.length}</span><span class="gs">${extra} ${g.key==="need"||!kn?"":fh(hrs)}</span></header>
    <ul class="rows">${g.items.map(c=>row(c,i++)).join("")}</ul></section>`}).join("")||`<p class="mute">No changes proposed for this window.</p>`;
  const rows=rowsFlat();if(cur>=rows.length)cur=Math.max(0,rows.length-1);
}

/* ---------- drawer ---------- */
function methodRows(c){
  const m=D.method||{},t=c.saving||{};
  return [["Time",t.hours,fh(t.hours),m.time],["Tokens",t.tokens,ft(t.tokens),m.tokens],["Cost",t.usd,fu(t.usd),m.usd],["Calls",t.actions,fn(t.actions),m.actions]]
    .map(r=>`<dt>${r[0]}</dt><dd><b>${r[2]}</b> <span class="mute">${r[3]?"· "+esc(r[3]):""}</span></dd>`).join("");
}
function drawer(){
  const el=$("#drawer"),c=find(openId);
  if(!c){el.hidden=true;$("#scrim").hidden=true;return}
  const fs=findingsOf(c), sr=series(c);
  const act=SELECTABLE(c)?`<button class="btn" data-apply="${esc(c.id)}" ${!TOKEN||busy?"disabled":""}>${"Apply"} <kbd>a</kbd></button>`
    :canUndo(c)?`<button class="btn line" data-undo="${esc(c.id)}" ${busy?"disabled":""}>Undo <kbd>u</kbd></button>`:"";
  const why=c.reason||(c.status==="conflict"&&(c.blocking||[]).length?"undo first: "+c.blocking.join(", "):"");
  el.innerHTML=`<div class="dh"><h2 tabindex="-1" id="dTitle">${esc(c.label)}</h2><button class="ghost" id="dClose" aria-label="Close details">${IC.close}</button></div>
  <div class="db">
    <div class="big">${H(c)===null?UNK:neg(c)?"Setup":"−"+fh(H(c))}</div>
    <p class="mute">${neg(c)?"No measured saving":`${ft(c.saving&&c.saving.tokens)} tokens · ${fu(c.saving&&c.saving.usd)} · ${fn(c.saving&&c.saving.actions)} fewer calls`}</p>
    <div class="pills"><span class="chip ${esc(c.evidence)}"><i></i>${esc(EVI[c.evidence]||UNK)}</span><span class="chip"><span class="dot ${esc(c.risk)}" style="width:8px;height:8px"></span>${esc(RISK[c.risk]||"Risk unknown")}</span><span class="chip">${esc(STAT[c.status]||c.status)}</span></div>
    ${c.why?`<p class="wy-d" style="margin-top:12px">${esc(c.why)}</p>`:""}
    ${why?`<p style="margin-top:12px"><b>${c.status==="failed"?"Failed: ":""}</b>${esc(why)}</p>`:""}
    ${c.status==="applied"&&c.undoable!==true?`<p class="mute" style="margin-top:12px">Undo is not available for this change.</p>`:""}
    <h3>Mechanism</h3><p><b>${esc(c.mechanism||UNK)}</b> · ${hs(c)||UNK}</p><p class="mute">${esc(MECH[c.mechanism]||"")}</p>
    <h3>Targets</h3>${(c.targets||[]).length?`<ul class="list">${c.targets.map(t=>`<li class="mono">${esc(t)}</li>`).join("")}</ul>`:`<p class="mute">${UNK}</p>`}
    <h3>Evidence</h3><p>${esc(EVTXT[c.evidence]||"No evidence level recorded.")}</p>
    ${fs.map(f=>`<p class="mute">${esc(f.label)}: ${fn(f.calls)} calls, about ${fh(f.est_hours)} observed in this window.</p>`).join("")}
    ${sr.length>1?`${spark(sr,400,64,"dspark")}<div class="ax"><span>${esc(sr[0][0])}</span><span>last 30 days</span><span>${esc(sr[sr.length-1][0])}</span></div>`:""}
    <h3>Method</h3><dl class="kv">${methodRows(c)}</dl>
  </div>
  <div class="df">${act}<span class="grow"></span><span class="mute" style="font-size:12px"><kbd>j</kbd> <kbd>k</kbd> next</span></div>`;
  el.hidden=false;$("#scrim").hidden=!matchMedia("(max-width:700px)").matches;
}
function open(id,focus){
  if(!openId)lastFocus=document.activeElement;
  openId=id;const i=rowsFlat().findIndex(c=>c.id===id);if(i>=0)cur=i;
  list();drawer();if(focus!==false)$("#dTitle").focus();
}
function close(){
  if(!openId)return;const id=openId;openId=null;list();drawer();
  const b=document.querySelector(`[data-open="${CSS.escape(id)}"]`);(b||lastFocus||document.body).focus();
}

/* ---------- details ---------- */
function bars(h){
  const cats=h.categories||[],mx=Math.max(...cats.map(c=>num(c.value)||0),1);
  return `<div class="bars">${cats.map(c=>`<div class="bar ${h.id==="codex"?"c":""}"><span>${esc(c.label)}</span><s style="width:${(num(c.value)||0)/mx*100}%"></s><span>${fn(c.value)}</span></div>`).join("")}</div>`;
}
function activity(){
  const hs_=D.harnesses||[];const days=[...new Set(hs_.flatMap(h=>(h.daily||[]).map(d=>d.date)))].sort();
  if(days.length<2)return `<p class="mute">${UNK}</p>`;
  const tot=days.map(d=>hs_.reduce((a,h)=>a+(num(((h.daily||[]).find(x=>x.date===d)||{}).est_hours)||0),0));
  const mx=Math.max(...tot,1e-9),w=600,h=96,bw=w/days.length;
  return `<svg class="chart" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" role="img" aria-label="Estimated agent hours per day, ${esc(days[0])} to ${esc(days[days.length-1])}, peak ${fh(mx)}">${tot.map((v,i)=>`<rect x="${(i*bw+1).toFixed(1)}" y="${(h-v/mx*h).toFixed(1)}" width="${(bw-2).toFixed(1)}" height="${(v/mx*h).toFixed(1)}" rx="2" fill="var(--acc)" opacity=".8"/>`).join("")}</svg>
  <div class="ax"><span>${esc(days[0])}</span><span>est. agent hours per day, peak ${fh(mx)}</span><span>${esc(days[days.length-1])}</span></div>`;
}
function more(){
  const M=D.metrics||{},ch=D.changes||[],P=D.parity||{},X=D.context||{},hr=D.harnesses||[];
  const rec=(k0,f0)=>{const k=k0,z=v=>v!==null&&Math.abs(v)<({hours:.05,tokens:1e3,usd:.01,actions:.5}[k]);const f=f0;const m=M[k]||{},b=num(m.before),a=num(m.after),s=sum(ch,c=>c.saving&&c.saving[k]);
    const gap=b!==null&&a!==null?Math.abs((b-a)-s):null;
    return `<tr><td>${{hours:"Agent time",tokens:"Tokens",usd:"Cost",actions:"Calls"}[k]}</td><td>${f(b)}</td><td>${f(a)}</td><td>${b!==null&&a!==null?(z(b-a)?"None":"−"+f(b-a)):UNK}</td><td>${z(s)?"None":"−"+f(s)}</td><td>${gap===null?UNK:gap<=Math.max(1e-6,Math.abs(s)*0.005)?"adds up":"differs by "+f(gap)}</td></tr>`};
  const bad=["hours","tokens","usd","actions"].some(k=>{const m=M[k]||{};const g=Math.abs((m.before-m.after)-sum(ch,c=>c.saving&&c.saving[k]));return !isFinite(g)||g>Math.max(1e-6,Math.abs(m.before-m.after)*0.005)});
  const yn=v=>v===true?"Same":v===false?"Differs":UNK;
  const lst=a=>Array.isArray(a)&&a.length?a.map(esc).join(", "):"none";
  $("#moreBody").innerHTML=`
  <h3>Do the numbers add up?</h3>
  <table class="tbl"><thead><tr><th></th><th>Before</th><th>After</th><th>Metric drop</th><th>Sum of fixes</th><th>Check</th></tr></thead><tbody>${rec("hours",fh)}${rec("tokens",ft)}${rec("usd",fu)}${rec("actions",fn)}</tbody></table>
  ${bad?`<p class="warnbox">The report's before/after totals do not match the sum of its fixes. The headline uses the sum of fixes.</p>`:""}
  <p class="note">Method: ${["time","tokens","usd","actions"].map(k=>`${k} ${esc((D.method||{})[k]||UNK)}`).join(" · ")}</p>
  <h3>Claude Code vs Codex</h3>
  <table class="tbl"><thead><tr><th></th><th>Calls</th><th>Sessions</th><th>Agent time</th><th>Tokens</th><th>Cost</th></tr></thead><tbody>${hr.map(h=>`<tr><td>${h.id==="claude"?"Claude Code":h.id==="codex"?"Codex":esc(h.id)}</td><td>${fn(h.calls)}</td><td>${fn(h.sessions)}</td><td>${fh(h.est_hours)}</td><td>${ft(h.est_tokens)}</td><td>${fu(h.est_usd)}</td></tr>`).join("")}</tbody></table>
  <div class="cols" style="margin-top:18px">${hr.map(h=>`<div><p class="mute" style="margin:0 0 8px">Waste by kind, ${h.id==="claude"?"Claude Code":h.id==="codex"?"Codex":esc(h.id)}</p>${bars(h)}</div>`).join("")}</div>
  <h3>Activity</h3>${activity()}
  <h3>Setup parity</h3>
  <dl class="kv"><dt>Rules</dt><dd>${yn(P.rules_same)}</dd><dt>Hooks</dt><dd>${yn(P.hooks_same)}</dd><dt>MCP servers</dt><dd>${yn(P.mcp_same)}</dd><dt>Skills only in Claude Code</dt><dd>${lst(P.skills_only_claude)}</dd><dt>Skills only in Codex</dt><dd>${lst(P.skills_only_codex)}</dd></dl>
  <h3>Startup context</h3>
  <dl class="kv"><dt>Claude Code base</dt><dd>${ft(X.claude_base_tokens)} tokens</dd><dt>Claude Code user rules</dt><dd>${ft(X.claude_user_tokens)} tokens</dd><dt>Codex AGENTS.md</dt><dd>${num(X.codex_agents_md_bytes)===null?UNK:Math.round(X.codex_agents_md_bytes/1000)+" kB"}</dd></dl>`;
}

/* ---------- actions ---------- */
function toast(msg,err){
  const t=document.createElement("div");t.className="toast"+(err?" err":"");t.textContent=msg;$("#toasts").appendChild(t);setTimeout(()=>t.remove(),err?7000:3500);
}
async function post(url,body){
  if(busy||!TOKEN)return;busy=true;paint();
  try{
    const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-Retrospect-Token":TOKEN},body:JSON.stringify(body)});
    const j=await r.json().catch(()=>({}));
    if(j.report&&j.report.metrics)D=j.report;
    const res=j.results||[],bad=res.filter(x=>!x.ok);
    if(bad.length)bad.slice(0,3).forEach(b=>{const c=find(b.id);
      toast(`${c?c.label:b.id}: ${b.status||"failed"}${b.reason?", "+b.reason:""}${b.blocking&&b.blocking.length?" (undo first: "+b.blocking.join(", ")+")":""}`,true)});
    else if(!r.ok)throw new Error("http "+r.status);
    const n=res.length-bad.length;
    if(n>0)toast(url==="/api/apply"?`Applied ${n} ${n===1?"change":"changes"}`:`Undone ${n} ${n===1?"change":"changes"}`);
  }catch(e){toast("Could not reach the local server. Nothing was changed.",true)}
  busy=false;paint();
}
function applyOne(id){const c=find(id);if(!c||!SELECTABLE(c)){toast("Nothing to apply here: "+(c?STAT[c.status].toLowerCase():"no change selected"));return}if(!TOKEN){toast("Read-only: open through the cc-retrospect local server to apply");return}post("/api/apply",{ids:[id]})}
function undoOne(id){const c=find(id);if(!c||!canUndo(c)){toast(c&&c.status==="applied"?"Undo is not available for this change":"Nothing to undo here");return}post("/api/undo",{id})}
function undoAll(){post("/api/undo-all",{})}

/* ---------- render + events ---------- */
function paint(){
  const act=document.activeElement,key=act&&(act.dataset.open||act.dataset.apply||act.dataset.undo||act.dataset.pick||act.id);
  syncSel();
  $("#win").textContent=D.window&&D.window.from?`${D.window.from} to ${D.window.to}`:"";
  strip();list();drawer();more();themeBtn();
  if(key){const q=act.dataset.open?`[data-open="${CSS.escape(key)}"]`:act.dataset.apply?`[data-apply="${CSS.escape(key)}"]`:act.dataset.undo?`[data-undo="${CSS.escape(key)}"]`:act.dataset.pick?`[data-pick="${CSS.escape(key)}"]`:"#"+key;
    const n=document.querySelector(q);if(n&&!n.disabled)n.focus()}
}
document.addEventListener("click",e=>{
  const t=e.target.closest("[data-open],[data-apply],[data-undo],[data-pick],#undoAll,#dClose,#scrim,#helpBtn,#themeBtn");if(!t)return;
  if(t.dataset.open)open(t.dataset.open);
  else if(t.dataset.apply)applyOne(t.dataset.apply);
  else if(t.dataset.undo)undoOne(t.dataset.undo);
  else if(t.dataset.pick){const id=t.dataset.pick;sel.has(id)?sel.delete(id):sel.add(id);paint()}
  else if(t.id==="undoAll")undoAll();
  else if(t.id==="dClose"||t.id==="scrim")close();
  else if(t.id==="helpBtn")$("#help").showModal();
  else if(t.id==="themeBtn"){const d=isDark()?"light":"dark";document.documentElement.dataset.theme=d;store.set("cc-inbox-theme",d);themeBtn()}
});
function move(d){
  const rows=rowsFlat();if(!rows.length)return;
  cur=Math.min(rows.length-1,Math.max(0,cur+d));
  if(openId){openId=rows[cur].id;list();drawer()}else list();
  const b=document.querySelector(`[data-open="${CSS.escape(rows[cur].id)}"]`);
  if(b){b.focus();b.scrollIntoView({block:"nearest"})}
}
document.addEventListener("keydown",e=>{
  if(e.metaKey||e.ctrlKey||e.altKey||$("#help").open)return;
  if(/^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName))return;
  const rows=rowsFlat(),c=find(openId)||rows[cur];
  if(e.key==="Escape")close();
  else if(e.key==="j"){e.preventDefault();move(1)}
  else if(e.key==="k"){e.preventDefault();move(-1)}
  else if(e.key==="Enter"&&(document.activeElement===document.body)&&c)open(c.id);
  else if(e.key==="a"&&c)applyOne(c.id);
  else if(e.key==="u"&&c)undoOne(c.id);
  else if(e.key==="?")$("#help").showModal();
});
paint();
