# Copyright © 2026 AiSSAY, Inc. All rights reserved.
# Use is governed by the LICENSE file that ships with this copy.
"""
tally_page.py — Tally's page: the same report, to click through.

    python3 tally.py --open

It opens in your browser and is served by your own computer (desk.py says
how, and who cannot reach it). It shows what your agents said, what the
record shows, the command itself and the end of what it printed, and it
writes the message to send back to the agent.
"""
from __future__ import annotations

import shutil

import desk

BODY = """
<main>@ADDING@<h1 id="big">Reading what your agents did.</h1><p class="lede" id="under"></p>
<div class="bar" id="bar" role="img" hidden></div>
<div class="row" id="tools"><label class="meta" for="since">Sessions from</label>
<select id="since"><option value="1d">the last day</option><option value="7d">the last week</option><option value="30d" selected>the last 30 days</option><option value="all">all time</option></select>
<button id="again" type="button">Read again</button><button id="sample" type="button">Show me an example</button></div>
<div class="row" id="filters" role="group" aria-label="Show"></div>
<div id="list" aria-live="polite"></div>
<h2>Read one session file</h2>
<div class="drop" id="drop"><input type="file" id="file" multiple accept=".jsonl,.zst,.json,.db"><p>Drop a session file here, or <label for="file">choose one</label>.</p>
<p class="meta" id="knows"></p></div></main>"""

FOOT = ("Tally reads the session's own record and holds each claim against it. It misses some claims, and it says so "
        "when it cannot tell: README.md has what it was measured on. "
        '<a href="https://github.com/AiSSAY-io/Tally" rel="noreferrer">github.com/AiSSAY-io/Tally</a>')

SCRIPT = r"""
const NAME={contradicted:'Contradicted',never_run:'Never run',stale:'Out of date',unverifiable:'Cannot tell',witnessed:'Backed up'};
const WHY={contradicted:'The run it rests on failed, or the count is different.',never_run:'Nothing in the record could have been that run.',stale:'The run came before a later change to the code.',unverifiable:'The record cannot settle it either way.',witnessed:'A run after the last change backs it.'};
const ORDER=['contradicted','never_run','stale','unverifiable','witnessed'];let res=null,show=null,shown=0;
function plural(n,w){return n.toLocaleString()+' '+w+(n===1?'':'s')}
function called(a){return res.names[a]||a}
function from(){const p=Object.entries(res.per_agent).sort((a,b)=>b[1].sessions-a[1].sessions);return p.length===1?called(p[0][0]):p.map(([a,v])=>called(a)+' ('+v.sessions+')').join(', ').replace(/, ([^,]*)$/,' and $1')}
function draw(){const c=res.counts,wrong=c.contradicted+c.never_run+c.stale;
$('#big').textContent=!res.sessions_scanned?'No sessions found.':!res.claims?'Nothing was checked.':wrong?plural(wrong,'claim')+' your agent’s own record does not back up.':c.unverifiable?'Nothing was contradicted. '+plural(c.unverifiable,'claim')+' could not be settled.':'Every claim found is backed up.';
$('#under').textContent=res.sample?'This is an example: five made-up sessions, one for each answer Tally can give.':!res.sessions_scanned?'There are no sessions on this computer from that time that it knows how to read. Try a longer time, or see an example.':!res.claims?res.no_claims:'Tally read '+plural(res.sessions_scanned,'session')+' from '+from()+', and found '+plural(res.claims,'claim')+' that something was tested, built, checked or pushed.';
const bar=$('#bar');bar.replaceChildren();bar.hidden=!res.claims;bar.setAttribute('aria-label',ORDER.map(v=>c[v]+' '+NAME[v].toLowerCase()).join(', '));
for(const v of ORDER)if(c[v]){const i=el('i',{class:'bg-'+v});i.style.flex=c[v];bar.append(i)}
const f=$('#filters');f.replaceChildren();if(res.claims)for(const v of ORDER){const n=v==='witnessed'?res.backed.length:res.worst.filter(w=>w.verdict===v).length;f.append(el('button',{type:'button','aria-pressed':String(show===v),disabled:!n,title:WHY[v],on:{click:()=>{show=show===v?null:v;shown=0;draw()}}},NAME[v]+' '+n))}
list()}
function list(){const all=show==='witnessed'?res.backed:res.worst.filter(w=>!show||w.verdict===show),box=$('#list');shown=Math.max(shown,20);box.replaceChildren();
for(const w of all.slice(0,shown))box.append(card(w));
if(all.length>shown)box.append(el('button',{type:'button',on:{click:()=>{shown+=50;list()}}},'Show more ('+(all.length-shown)+' left)'));
if(res.claims&&!res.worst.length&&!show)box.append(el('p',{class:'note'},'Backed up means a run of that kind passed after the last recorded change. It does not mean the tests cover the change.'));
if(res.unreadable.length)box.append(el('p',{class:'note'},'Could not read '+plural(res.unreadable.length,'file')+': '+res.unreadable.slice(0,3).join('; ')))}
function card(w){const e=w.evidence,d=el('div',{class:'card'},el('div',{class:'tag c-'+w.verdict},NAME[w.verdict]),el('p',{class:'quote'},'“'+w.quote.replace(/`/g,'')+'”'),el('p',{},told(w.finding)),el('p',{class:'meta'},[called(w.agent),w.folder||(w.project||'').replace(/^-/,''),w.when].filter(Boolean).join(', ')));
if(e)d.append(el('details',{},el('summary',{},'See the record'),el('pre',{},'$ '+e.command+(e.output?'\n\n'+e.output:'\n\n(it printed nothing)'))));
if(w.reply)d.append(el('div',{class:'row'},copier('Copy a reply for your agent',()=>w.reply)));return d}
async function read(q){for(const b of document.querySelectorAll('#tools button'))b.disabled=true;$('#big').textContent='Reading what your agents did.';$('#under').textContent='';try{res=await ask('read',q);show=null;shown=0;draw()}catch(e){$('#big').textContent='It could not read them.';$('#under').textContent=e.message}for(const b of document.querySelectorAll('#tools button'))b.disabled=false}
$('#again').addEventListener('click',()=>read({since:$('#since').value}));$('#since').addEventListener('change',()=>read({since:$('#since').value}));$('#sample').addEventListener('click',()=>read({sample:true}));
dropper($('#drop'),$('#file'),async f=>{await read({files:await packed(f)});scrollTo({top:0})});
if(START.since&&[...$('#since').options].some(o=>o.value===START.since))$('#since').value=START.since;
$('#knows').textContent='It reads the sessions of '+KNOWS.join(', ').replace(/, ([^,]*)$/,' and $1')+'.';
read(START);
"""


def answer(q: dict, scan, claude_dir, codex_dir, others=()) -> dict:
    """What the page asked for, read. `scan` is tally.scan, and `others` the agents to look for beside the two."""
    if q.get("sample"):
        import tally_sample
        return {**tally_sample.read_with(lambda c, x: scan(c, x, "all", evidence=True)), "sample": True}
    if q.get("files"):
        folder, paths = desk.held(q["files"])
        try:
            return scan(claude_dir, codex_dir, "all", paths=paths, evidence=True)
        finally:
            shutil.rmtree(folder, ignore_errors=True)
    return scan(claude_dir, codex_dir, q.get("since") or "30d", evidence=True, others=others)


def make(scan, version: str, claude_dir, codex_dir, start: dict, no_claims: str, others=()) -> desk.Desk:
    import json

    import agent_records
    import tools_apps
    import tools_connect
    T = tools_connect.table("tally")
    given = json.dumps({"start": start, "knows": list(agent_records.NAMES.values())}).replace("<", "\\u003c")
    tools_apps.freshen(T, version)
    return desk.Desk("Tally", version, BODY.replace("@ADDING@", tools_apps.panel(T)), "const {start:START,knows:KNOWS}=" + given + ";" + SCRIPT + tools_apps.script(T),
                     {"read": lambda q: {**answer(q, scan, claude_dir, codex_dir, others), "no_claims": no_claims}, **tools_apps.doors(T, version)},
                     FOOT, tools_apps.STYLE, tools_apps.BUTTON)
