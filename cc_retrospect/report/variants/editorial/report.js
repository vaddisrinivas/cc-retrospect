"use strict";
const $=(s,r=document)=>r.querySelector(s);
const esc=v=>String(v==null?"":v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let D=JSON.parse($("#data").textContent);
const meta=document.querySelector('meta[name="retrospect-token"]');
const PH="{"+"{TOKEN}"+"}"; const TOKEN = meta && meta.content && meta.content!==PH ? meta.content : "";

/* ---------- formatting: null / non-finite is "Unknown", never 0 or NaN ---------- */
const UNK="Unknown";
const fin=v=>typeof v==="number"&&Number.isFinite(v)?v:null;
const trim=s=>s.replace(/\.0$/,"");
/* Precision rule: hours always show one decimal, so every total and its parts add up on screen. */
const fH=v=>{v=fin(v);return v===null?UNK:Math.abs(v)<1e-9?"0 h":Math.abs(v)<.05?"<0.1 h":v.toFixed(1)+" h"}; // 0 and tiny values never print as "0.0 h"
const fU=v=>{v=fin(v);return v===null?UNK:"$"+Math.round(v).toLocaleString("en-US")};
const fT=v=>{v=fin(v);if(v===null)return UNK;const a=Math.abs(v);return a>=1e6?trim((v/1e6).toFixed(1))+"M":a>=1e3?Math.round(v/1e3)+"k":String(Math.round(v))};
const fN=v=>{v=fin(v);return v===null?UNK:Math.round(v).toLocaleString("en-US")};
const MON=["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
const fD=iso=>{const m=/^(\d{4})-(\d{2})-(\d{2})/.exec(iso||"");return m&&MON[+m[2]-1]?`${+m[3]} ${MON[+m[2]-1]}`:UNK};
const NAMES={claude:"Claude Code",codex:"Codex"};
const hn=id=>NAMES[id]||String(id);
const join=a=>a.length<2?a.join(""):a.slice(0,-1).join(", ")+" and "+a[a.length-1];
const MECH={hook:"A hook",rule:"A rule",config:"A config change",tool:"A tool",mcp:"An MCP server",skill:"A skill"};
const EV={measured:1,estimate:2,unverified:3};
const STATE={applied:"Applied",proposed:"Proposed",reverted:"Previously undone",failed:"Failed",manual:"Manual",conflict:"Conflict"};

/* ---------- model ---------- */
const sv=(c,k)=>fin(c.saving&&c.saving[k]);
function totals(){
  const t={};
  for(const k of ["hours","tokens","usd","actions"]){
    let all=0,app=0,unk=0;
    for(const c of D.changes||[]){const v=sv(c,k);if(v===null){unk++;continue}all+=v;if(c.status==="applied")app+=v}
    const m=(D.metrics&&D.metrics[k])||{},b=fin(m.before),a=fin(m.after);
    const gap=b!==null&&a!==null?(b-a)-all:null;
    t[k]={all,app,wait:all-app,unk,before:b,after:a,bad:gap!==null&&Math.abs(gap)>1e-6*Math.max(1,Math.abs(b))};
  }
  return t;
}
const byHours=(a,b)=>(sv(b,"hours")||0)-(sv(a,"hours")||0);
/* Negligible saving: hours < 0.05, tokens < 1000, usd < 0.01 (unknown stays unknown). If every fix is negligible the report is "quiet". */
const neg=c=>{const h=sv(c,"hours"),t=sv(c,"tokens"),u=sv(c,"usd");return h!==null&&h<.05&&!(t>=1e3)&&!(u>=.01)};
const quiet=()=>{const ch=D.changes||[];return ch.length>0&&ch.every(neg)};
const RN={none:0,low:1,medium:2,high:3};
const byRisk=(a,b)=>(RN[a.risk]??9)-(RN[b.risk]??9)||String(a.label).localeCompare(String(b.label));
const rank=()=>quiet()?byRisk:(a,b)=>byHours(a,b)||byRisk(a,b);
const canUndo=c=>c.status==="applied"&&c.undoable===true&&!!TOKEN;
const canApply=c=>!!TOKEN&&(c.status==="proposed"||c.status==="reverted");
let busy=false,focusKey="",theme="auto";
try{theme=localStorage.getItem("retrospect-ui-theme")||"auto"}catch(e){}
const applyTheme=()=>{if(theme==="auto")delete document.documentElement.dataset.theme;else document.documentElement.dataset.theme=theme};
applyTheme();

/* ---------- pieces ---------- */
const evMark=e=>{const k=EV[e]?e:"unverified";return `<a class="ev ev-${k}" href="#fn-${k}" aria-label="Evidence: ${k}, see footnote ${EV[k]}">${k}<sup>${EV[k]}</sup></a>`};
const finding=id=>(D.findings||[]).find(f=>f.id===id);

function row(c,done){
  const id=esc(c.id),why=(c.finding_ids||[]).map(finding).filter(Boolean)[0];
  const risk=c.risk||"unknown";
  const dis=canApply(c)?"":" disabled";
  const label=esc(c.label);
  let act="",note="";
  if(c.status==="proposed")act=`<button class="btn primary-row" data-apply="${id}" data-key="a-${id}" aria-label="Apply ${label}"${dis}>Apply</button>`;
  else if(c.status==="reverted")act=`<button class="btn" data-apply="${id}" data-key="a-${id}" aria-label="Apply ${label}"${dis}>Apply</button>`;
  else if(c.status==="applied")act=canUndo(c)?`<button class="btn" data-undo="${id}" data-key="u-${id}" aria-label="Undo ${label}">Undo</button>`:`<span class="state">${c.undoable===true?"Applied":"Applied"}</span>`;
  else act=`<span class="state bad">${esc(STATE[c.status]||c.status||UNK)}</span>`;
  if(c.reason)note=`<p class="note">${esc(c.reason)}</p>`;
  const tag=c.status==="reverted"?`<span class="tag">Previously undone</span>`:"";
  const targets=(c.targets||[]).join(", ");
  return `<li class="fix${done?" done":""}" title="${esc(targets)}"><span class="n" aria-hidden="true"></span>
  <div class="b"><h3>${label}${tag}</h3>
  <p class="why">${c.why?esc(c.why):why?`${esc(why.label)}: ${fN(why.calls)} calls, ${fH(why.est_hours)} observed`:"No linked finding"}</p>
  <p class="meta">${esc(MECH[c.mechanism]||c.mechanism||"A change")} for ${esc(join((c.harness||[]).map(hn))||UNK)} &middot; <span class="risk-${esc(risk)}">risk ${esc(risk)}</span></p>${note}</div>
  <div class="sv"><strong>${neg(c)?"Setup":fH(sv(c,"hours"))}</strong><small>${evMark(c.evidence)} &middot; ${neg(c)?"No measured saving":`${fU(sv(c,"usd"))} &middot; ${fT(sv(c,"tokens"))} tokens`}</small></div>
  <div class="act">${act}</div></li>`;
}

function figure(t){
  const h=t.hours,tot=h.before;
  if(quiet())return `<p class="cap">Nothing measurable to fix yet.</p>`;
  if(tot===null||tot<=0)return `<p class="cap">Total hours: ${UNK}.</p>`;
  const rem=h.after!==null?h.after:Math.max(0,tot-h.all);
  const sum=h.app+h.wait+rem||1,pc=v=>(v/sum*100).toFixed(2);
  const wStart=pc(h.app);
  return `<figure class="fig" aria-label="${esc(`${fH(tot)} total: ${fH(h.app)} applied, ${fH(h.wait)} waiting, ${fH(rem)} remaining`)}">
  <div class="bar" role="img" aria-hidden="true"><i class="a" style="width:${pc(h.app)}%"></i><i class="w" style="width:${pc(h.wait)}%"></i><i class="r" style="width:${pc(rem)}%"></i></div>
  <span class="lab top" style="left:0"><b>${fH(h.app)}</b>applied</span>
  <span class="lab bot" style="left:${wStart}%"><b>${fH(h.wait)}</b>waiting</span>
  <span class="lab bot end" style="right:0"><b>${fH(rem)}</b>remaining</span></figure>
  <p class="cap">${fH(tot)} in total = ${fH(h.app)} applied + ${fH(h.wait)} waiting + ${fH(rem)} remaining. The first two are the sum of the estimated savings listed below, which is also the projected drop from ${fH(tot)} to ${fH(h.after)}.${h.bad?` <strong>These do not reconcile: savings sum to ${fH(h.all)} but the metrics say ${fH(tot-h.after)}.</strong>`:""}${h.unk?` ${h.unk} change(s) have unknown hour savings and are left out.`:""}</p>`;
}

function spark(f){
  const v=(f.daily||[]).map(d=>fin(d&&d.value)),ok=v.filter(x=>x!==null);
  if(ok.length<2)return `<p class="muted">${UNK}</p>`;
  const W=140,H=32,P=3,mx=Math.max(...ok)||1,n=v.length;
  const pts=[];v.forEach((y,i)=>{if(y!==null)pts.push([P+i*(W-2*P)/(n-1),H-P-y/mx*(H-2*P),y,i])});
  const pk=pts.reduce((a,b)=>b[2]>a[2]?b:a);
  const d=pts.map((p,i)=>(i?"L":"M")+p[0].toFixed(1)+" "+p[1].toFixed(1)).join("");
  const day=f.daily[pk[3]]&&f.daily[pk[3]].date;
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" role="img" aria-label="Daily trend, peak ${esc(pk[2])} on ${esc(fD(day))}"><path d="${d}"/><circle class="pk" cx="${pk[0].toFixed(1)}" cy="${pk[1].toFixed(1)}" r="2.4"/></svg>`;
}

function compare(){
  const hs=D.harnesses||[];if(!hs.length)return "";
  const top=h=>{const c=(h.categories||[]).filter(x=>fin(x.value)!==null).sort((a,b)=>b.value-a.value)[0];return c?`${esc(c.label)} (${fN(c.value)})`:UNK};
  const rows=[["Sessions",h=>fN(h.sessions)],["Tool calls",h=>fN(h.calls)],["Time (est.)",h=>fH(h.est_hours)],["Tokens (est.)",h=>fT(h.est_tokens)],["Cost (est.)",h=>fU(h.est_usd)],["Biggest waste category",top]];
  return `<table><caption>Whole window, ${esc(fD(D.window&&D.window.from))} to ${esc(fD(D.window&&D.window.to))}. Rows marked est. are estimates.</caption>
  <thead><tr><th scope="col"><span class="sr" hidden>Measure</span></th>${hs.map(h=>`<th scope="col">${esc(hn(h.id))}</th>`).join("")}</tr></thead>
  <tbody>${rows.map(([l,f])=>`<tr><th scope="row">${l}</th>${hs.map(h=>`<td>${f(h)}</td>`).join("")}</tr>`).join("")}</tbody></table>`;
}

function parity(){
  const P=D.parity||{},C=D.context||{};
  const oc=P.skills_only_claude||[],ox=P.skills_only_codex||[];
  const items=[["Rules",P.rules_same],["Hooks",P.hooks_same],["MCP servers",P.mcp_same],["Skills",oc.length+ox.length===0]];
  const same=items.filter(i=>i[1]===true).map(i=>(i[0]==="MCP servers"?i[0]:i[0].toLowerCase())),diff=items.filter(i=>i[1]===false).map(i=>(i[0]==="MCP servers"?i[0]:i[0].toLowerCase()));
  const cap=s=>s.charAt(0).toUpperCase()+s.slice(1);
  const base=fin(C.claude_base_tokens),usr=fin(C.claude_user_tokens),by=fin(C.codex_agents_md_bytes);
  const ctx=`${base!==null&&usr!==null?`Claude Code starts every session with about ${fT(base+usr)} tokens of context (${fT(base)} built in, ${fT(usr)} yours)`:`Claude Code startup context: ${UNK}`}; Codex reads an AGENTS.md of ${by!==null?fN(by/1000)+" kB":UNK}.`;
  const sent=(same.length?`${cap(join(same))} ${same.length>1?"are":"is"} the same in both tools. `:"")+(diff.length?`${cap(join(diff))} ${diff.length>1?"differ":"differs"}.`:"");
  const detail=[["Rules",P.rules_same,"same in both"],["Hooks",P.hooks_same,"same in both"],["MCP servers",P.mcp_same,"same in both"]].map(([n,v,s])=>`<li class="${v===true?"ok":v===false?"no":""}"><span class="g" aria-hidden="true">${v===true?"&#10003;":v===false?"&#10007;":"?"}</span>${n}<span class="d">${v===true?s:v===false?"differs":UNK}</span></li>`).join("")
   +`<li class="${oc.length+ox.length?"no":"ok"}"><span class="g" aria-hidden="true">${oc.length+ox.length?"&#10007;":"&#10003;"}</span>Skills<span class="d">${oc.length+ox.length?`${oc.length?`only Claude Code: ${esc(oc.join(", "))}`:""}${oc.length&&ox.length?"<br>":""}${ox.length?`only Codex: ${esc(ox.join(", "))}`:""}`:"same in both"}</span></li>`;
  return `<p>${esc(sent)||UNK}</p><ul class="check">${detail}</ul><p>${esc(ctx)}</p>`;
}

function footnotes(){
  const M=D.method||{};
  return `<aside class="notes" aria-label="Footnotes"><ol>
  <li id="fn-measured"><b>Measured.</b> Counted directly from the agent logs.</li>
  <li id="fn-estimate"><b>Estimate.</b> Derived from measured counts with an assumption about time or price. Read it as a range, not a receipt.</li>
  <li id="fn-unverified"><b>Unverified.</b> Not confirmed against the logs. Treat it as a guess.</li>
  <li id="fn-method"><details><summary><b>Method.</b> How the numbers were derived.</summary><dl>${["time","tokens","usd","actions"].map(k=>`<dt>${k}</dt><dd>${M[k]==null?UNK:esc(M[k])}</dd>`).join("")}</dl></details></li></ol>
  <p class="colophon">Report v${esc(D.version||UNK)}, generated ${esc(String(D.generated_at||UNK).slice(0,10))}. Hours show one decimal everywhere so totals and parts add up.</p></aside>`;
}

/* ---------- page ---------- */
function render(){
  const t=totals(),h=t.hours,ch=D.changes||[];
  const todo=ch.filter(c=>c.status==="proposed").sort(rank()).concat(ch.filter(c=>c.status==="reverted").sort(rank()));
  const blocked=ch.filter(c=>!["proposed","reverted","applied"].includes(c.status));
  const applied=ch.filter(c=>c.status==="applied").sort(rank());
  const next=todo.find(canApply)||todo[0];
  const w=D.window||{};
  const verdict=quiet()?`No big waste found in this window. ${todo.length?`${todo.length} setup ${todo.length===1?"fix is":"fixes are"} ready to review.`:"Setup fixes are already applied."}`:next?`${next.label} first${sv(next,"hours")!==null&&!neg(next)?`: est. ${fH(sv(next,"hours"))} possible`:""}.`:(ch.length?blocked.length?"Nothing is left to apply from here.":`All recommended fixes are in place.${h.app>=0.05?` Projected: about ${fH(h.app)} of agent time (estimate). The next report shows whether the waste actually dropped.`:""}`:"No fixes were proposed.");
  const stand=quiet()?`That time cost ${fU(t.usd.before)} and ${fT(t.tokens.before)} tokens. The ${ch.length} fixes below are setup changes with no measured saving yet.`:`That time cost ${fU(t.usd.before)} and ${fT(t.tokens.before)} tokens. The ${ch.length} fixes below are estimated at ${fU(t.usd.all)}, ${fT(t.tokens.all)} tokens and ${fN(t.actions.all)} fewer tool calls; ${fH(h.app)} of that is applied (projected, not yet re-measured).`;
  const undoAll=applied.some(canUndo);
  const app=$("#app");
  app.innerHTML=`<div class="page">
  <header class="mast"><span><b>cc-retrospect</b> &nbsp; Agent efficiency letter</span><span class="win">${esc(fD(w.from))} to ${esc(fD(w.to))} ${esc(String(w.to||"").slice(0,4))}</span><button class="link" data-theme data-key="theme" aria-label="Colour theme: ${theme}. Activate to change.">Theme: ${theme}</button></header>
  <div class="lede"><h1>Your agents spent <b>${fH(h.before)==UNK?UNK:fH(h.before).replace(" h"," hours")}</b> between ${esc(fD(w.from))} and ${esc(fD(w.to))}. ${quiet()?"No big waste found.":`<b>${fH(h.all)==UNK?UNK:fH(h.all).replace(" h","")}</b> of them look avoidable (estimate).`}<sup><a href="#fn-method" aria-label="Method, footnote 4">4</a></sup></h1>
  <div class="verdict"><p>${esc(verdict)}</p>${next?`<button class="btn primary" data-apply="${esc(next.id)}" data-key="a-${esc(next.id)}"${canApply(next)&&!busy?"":" disabled"}>Apply ${esc(next.label)}</button>`:""}</div>
  ${TOKEN?"":`<p class="ro">Read-only: open through the cc-retrospect local server to apply</p>`}
  <p class="stand">${esc(stand)}</p></div>
  ${figure(t)}
  <section id="fixes" aria-labelledby="h-fix"><h2 id="h-fix">What to fix, in order</h2>
   ${todo.length?`<ol class="fixes">${todo.map(c=>row(c)).join("")}</ol>`:`<p class="foot">Nothing waiting.</p>`}
   ${blocked.length?`<p class="sub">Cannot be applied from here</p><ol class="fixes">${blocked.map(c=>row(c)).join("")}</ol>`:""}
   ${quiet()?"":`<p class="foot">Waiting in total: ${fH(h.wait)}.${h.unk?" Some savings are unknown.":""}</p>`}
   ${applied.length?`<p class="sub"><span>Already applied</span>${undoAll?`<button class="link" data-undo-all data-key="uall">Undo all</button>`:""}</p><ol class="fixes">${applied.map(c=>row(c,true)).join("")}</ol>`:""}
  </section>
  <section aria-labelledby="h-trend"><h2 id="h-trend">How it trended</h2>
   <p class="intro">Observed waste per finding, one value a day, each on its own scale. The dot marks the worst day. These are what was seen, not what a fix returns.</p>
   <ul class="multiples">${(D.findings||[]).map(f=>`<li><h3>${esc(f.label)}</h3>${spark(f)}<small>${fH(f.est_hours)} observed &middot; ${fN(f.calls)} calls</small></li>`).join("")}</ul></section>
  <section aria-labelledby="h-cmp"><h2 id="h-cmp">Claude Code and Codex, side by side</h2>${compare()}</section>
  <section class="parity" aria-labelledby="h-par"><h2 id="h-par">Setup parity</h2>${parity()}</section>
  ${footnotes()}</div>`;
  if(focusKey){const el=app.querySelector(`[data-key="${CSS.escape(focusKey)}"]`);if(el&&!el.disabled)el.focus()}
}

/* ---------- actions ---------- */
function toast(kind,text){
  const el=document.createElement("div");el.className="toast "+kind;
  const s=document.createElement("span");s.textContent=text;
  const b=document.createElement("button");b.type="button";b.setAttribute("aria-label","Dismiss");b.textContent="×";b.onclick=()=>el.remove();
  el.append(s,b);$("#toasts").append(el);setTimeout(()=>el.remove(),kind==="err"?12000:6000);
}
async function post(url,body){
  if(busy||!TOKEN)return;
  busy=true;render();
  const names=Object.fromEntries((D.changes||[]).map(c=>[c.id,c.label]));
  try{
    const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-Retrospect-Token":TOKEN},body:JSON.stringify(body)});
    let j=null;try{j=await r.json()}catch(e){}
    const res=j&&Array.isArray(j.results)?j.results:[];
    if(j&&j.report&&typeof j.report==="object")D=j.report;
    for(const x of res){
      const n=names[x.id]||x.id;
      if(x.ok)toast("ok",`${n}: ${x.status||"done"}`);
      else toast("err",`${n}: ${x.status||"failed"}${x.reason?". "+x.reason:""}${x.blocking&&x.blocking.length?` (undo first: ${x.blocking.join(", ")})`:""}`);
    }
    if(!r.ok&&!res.length)toast("err",`The server refused the request (HTTP ${r.status}). Nothing was changed.`);
  }catch(e){toast("err","Could not reach the local server. Nothing was changed.")}
  busy=false;render();
}
document.addEventListener("click",e=>{
  const a=e.target.closest("[data-apply],[data-undo],[data-undo-all],[data-theme],a[href='#fn-method']");
  if(!a)return;
  focusKey=a.dataset.key||"";
  if(a.dataset.apply)post("/api/apply",{ids:[a.dataset.apply]});
  else if(a.dataset.undo)post("/api/undo",{id:a.dataset.undo});
  else if("undoAll" in a.dataset)post("/api/undo-all",{});
  else if("theme" in a.dataset){theme=theme==="auto"?"light":theme==="light"?"dark":"auto";try{localStorage.setItem("retrospect-ui-theme",theme)}catch(x){}applyTheme();render()}
  else{const d=$("#fn-method details");if(d)d.open=true}
});
window.addEventListener("beforeprint",()=>document.querySelectorAll("details").forEach(d=>{d.open=true}));
render();
