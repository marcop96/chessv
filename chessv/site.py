"""Static site generation: one page per game + an index page (GitHub Pages friendly)."""
from __future__ import annotations

import json
import os

CSS = """
:root{
  --bg:#07090a; --card:#101618; --line:#1d2628; --ink:#ece7dd; --muted:#8b918c;
  --gold:#f3c862; --emerald:#2ee6a8; --violet:#b18cff; --coral:#ff7a6b;
  --sq-light:#d9c6a5; --sq-dark:#6a4a34;
  --mono:"JetBrains Mono",ui-monospace,SFMono-Regular,Menlo,monospace;
  --disp:"Space Grotesk",system-ui,sans-serif;
  --piece:"Apple Symbols","Segoe UI Symbol","Noto Sans Symbols 2","DejaVu Sans",serif;
}
*{box-sizing:border-box}
html,body{margin:0}
body{background:var(--bg);color:var(--ink);font-family:var(--mono);
  font-size:clamp(13px,.55vw + 11px,15px);line-height:1.6;-webkit-font-smoothing:antialiased;overflow-x:hidden;
  background-image:
    radial-gradient(900px 600px at 8% -8%, rgba(243,200,98,.10), transparent 60%),
    radial-gradient(800px 700px at 100% 0%, rgba(46,230,168,.09), transparent 55%),
    radial-gradient(700px 700px at 50% 120%, rgba(177,140,255,.08), transparent 60%);
  background-attachment:fixed}
.grain{position:fixed;inset:0;pointer-events:none;z-index:9;opacity:.045;mix-blend-mode:overlay;
  background-image:repeating-linear-gradient(0deg,#fff 0 1px,transparent 1px 3px)}
a{color:inherit}
header{position:sticky;top:0;z-index:8;backdrop-filter:blur(14px) saturate(140%);
  background:linear-gradient(#07090acc,#07090a99);border-bottom:1px solid var(--line)}
.hrow{max-width:1180px;margin:0 auto;padding:14px clamp(14px,3vw,26px);display:flex;align-items:center;gap:14px;flex-wrap:wrap}
.logo{font-family:var(--disp);font-weight:700;letter-spacing:-.02em;font-size:clamp(17px,1.6vw,21px);
  display:flex;align-items:center;gap:10px;text-decoration:none}
.logo b{background:linear-gradient(92deg,var(--gold),#fff2cf 40%,var(--emerald));-webkit-background-clip:text;background-clip:text;color:transparent}
.badge{font-size:10.5px;letter-spacing:.14em;text-transform:uppercase;padding:5px 10px;border-radius:999px;
  border:1px solid #2a2420;color:var(--gold);background:#f3c86212;white-space:nowrap}
.badge.g{color:var(--emerald);border-color:#1d3b32;background:#2ee6a80f}
.sub{font-size:12px;color:#9aa49e;letter-spacing:.02em;max-width:32ch;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
@media (max-width:700px){.sub{display:none}}
.badge.v{color:var(--violet);border-color:#2b2440;background:#b18cff10}
.spacer{flex:1}
.btn{font-family:var(--mono);font-size:12px;color:var(--ink);cursor:pointer;text-decoration:none;
  background:#131a1c;border:1px solid var(--line);border-radius:10px;padding:8px 12px;
  transition:transform .16s ease,border-color .16s ease,background .16s ease,color .16s ease}
.btn:hover{transform:translateY(-2px);border-color:#3b4a44;background:#182123;color:#fff}
.btn.gold{color:#100c05;background:linear-gradient(180deg,#f8d585,#e8b647);border-color:#c99b31;font-weight:700}
.btn.gold:hover{filter:brightness(1.07)}
main{max-width:1180px;margin:0 auto;padding:clamp(16px,2.4vw,30px) clamp(14px,3vw,26px) 40px;
  display:grid;gap:clamp(16px,2vw,26px);grid-template-columns:minmax(0,1.08fr) minmax(0,.92fr);align-items:start}
@media (max-width:900px){main{grid-template-columns:1fr}}
.board-wrap{display:grid;gap:12px}
.board-shell{position:relative;padding:clamp(8px,1.2vw,14px);border-radius:20px;
  background:linear-gradient(160deg,#151b1c,#0b0f10 60%);border:1px solid var(--line);
  box-shadow:0 30px 70px -30px #000,0 0 0 1px #ffffff06 inset}
.board{position:relative;width:100%;aspect-ratio:1/1;display:grid;grid-template-columns:repeat(8,1fr);
  grid-template-rows:repeat(8,1fr);border-radius:10px;overflow:hidden;box-shadow:0 0 0 1px #00000060}
.sq{position:relative;display:flex;align-items:center;justify-content:center;user-select:none}
.sq.l{background:var(--sq-light)}
.sq.d{background:var(--sq-dark)}
.sq .coord{position:absolute;font-size:9px;opacity:.42;color:#1c1409;font-weight:700}
.sq.d .coord{color:#fdf6e7;opacity:.3}
.sq .coord.f{bottom:2px;right:3px}
.sq .coord.r{top:1px;left:3px}
.pc{font-family:var(--piece);line-height:1;font-size:min(9.4vw,56px);transition:transform .18s ease}
@media (min-width:900px){.pc{font-size:min(4.6vw,56px)}}
.pc.w{color:#fdf7ec;text-shadow:0 0 1px #6a4a34,0 1px 0 #3b2617,0 2px 3px #00000055,0 0 14px #fff6d81f}
.pc.b{color:#1b1210;text-shadow:0 0 1px #efe3cc,0 1px 0 #000,0 2px 4px #00000066}
.sq.hl{box-shadow:inset 0 0 0 3px #f3c862cc,inset 0 0 30px #f3c86233}
.sq.hl2{box-shadow:inset 0 0 0 3px #2ee6a899,inset 0 0 30px #2ee6a833}
@keyframes pop{0%{transform:scale(.6)}60%{transform:scale(1.12)}100%{transform:scale(1)}}
.pc.pop{animation:pop .26s ease}
.controls{display:flex;align-items:center;gap:8px;flex-wrap:wrap}
#scrub{flex:1;min-width:120px;appearance:none;height:6px;border-radius:99px;outline:none;cursor:pointer;
  background:linear-gradient(90deg,var(--gold) var(--p,0%),#1c2426 var(--p,0%))}
#scrub::-webkit-slider-thumb{appearance:none;width:16px;height:16px;border-radius:50%;
  background:radial-gradient(circle at 35% 30%,#fff,#e8b647);border:1px solid #7a5a1c;
  box-shadow:0 0 0 4px #f3c86222,0 2px 6px #000a}
.counter{font-size:11.5px;color:var(--muted);letter-spacing:.1em;text-transform:uppercase;min-width:78px;text-align:right}
.panel{display:grid;gap:12px;align-content:start}
.card{background:linear-gradient(170deg,#121a1c,#0b1112 70%);border:1px solid var(--line);
  border-radius:16px;padding:13px 14px;position:relative;overflow:hidden}
.card h2{margin:0 0 10px;font-family:var(--disp);font-size:12px;letter-spacing:.2em;text-transform:uppercase;
  color:var(--muted);font-weight:500;display:flex;align-items:center;gap:8px}
.card h2::after{content:"";flex:1;height:1px;background:linear-gradient(90deg,var(--line),transparent)}
.framewrap{border-radius:12px;overflow:hidden;background:#0a0e0f;box-shadow:0 0 0 1px #ffffff08}
.framewrap img{width:100%;display:block;aspect-ratio:1/1;object-fit:cover}
.fcap{display:flex;justify-content:space-between;gap:10px;margin-top:9px;font-size:11px;color:var(--muted)}
.fcap b{color:var(--ink);font-weight:500}
.note{margin-top:8px;font-size:11.5px;color:var(--coral);background:#ff7a6b0e;border:1px solid #3a201c;
  border-radius:9px;padding:7px 9px;line-height:1.45}
.nowsan{font-family:var(--disp);font-size:clamp(22px,2.4vw,30px);font-weight:700;letter-spacing:-.02em;
  display:flex;align-items:baseline;gap:10px;flex-wrap:wrap}
.nowsan .plyn{font-family:var(--mono);font-size:12px;color:var(--gold);letter-spacing:.16em;text-transform:uppercase}
.tag{font-family:var(--mono);font-size:10px;letter-spacing:.16em;text-transform:uppercase;color:var(--emerald);
  border:1px solid #1d3b32;background:#2ee6a80f;border-radius:99px;padding:3px 8px}
.tag.warn{color:var(--coral);border-color:#3a201c;background:#ff7a6b10}
.comment{margin:8px 0 0;color:#cfc9bd;font-size:13px;max-width:62ch}
.mats{display:flex;gap:8px;flex-wrap:wrap;margin-top:11px}
.mat{font-size:11px;color:var(--muted);border:1px solid var(--line);border-radius:8px;padding:4px 8px}
.mat b{color:var(--ink)}
table.mv{width:100%;border-collapse:collapse;font-size:13px}
table.mv td{padding:5px 6px;border-bottom:1px solid #161e20}
table.mv td.n{color:#5f6a68;width:34px;font-size:11.5px}
table.mv .mvbtn{all:unset;cursor:pointer;display:flex;align-items:baseline;gap:7px;padding:5px 9px;
  border-radius:8px;width:100%;transition:background .15s ease,transform .15s}
table.mv .mvbtn:hover{background:#1b2528;transform:translateX(2px)}
table.mv .mvbtn .san{font-weight:700;font-size:14px}
table.mv .mvbtn .t{font-size:10px;color:#66706e}
table.mv td.cur .mvbtn{background:linear-gradient(90deg,#f3c86222,transparent);color:var(--gold)}
.fen{font-size:11.5px;color:#a9b3ad;word-break:break-all;line-height:1.5;background:#0a1011;
  border:1px solid #1a2224;border-radius:10px;padding:9px 10px}
.mini{display:flex;gap:8px;margin-top:9px;flex-wrap:wrap}
.stripwrap{max-width:1180px;margin:0 auto;padding:0 clamp(14px,3vw,26px) 26px}
.striplbl{font-size:10.5px;letter-spacing:.22em;text-transform:uppercase;color:var(--muted);margin:0 0 9px;
  display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.striplbl span{letter-spacing:.06em;text-transform:none;color:#5f6a68;font-size:11px}
.dotwarn{display:inline-block;width:6px;height:6px;border-radius:50%;background:var(--coral);box-shadow:0 0 8px var(--coral)}
.strip{display:flex;gap:8px;overflow-x:auto;padding:2px 2px 12px;scrollbar-width:thin}
.strip::-webkit-scrollbar{height:6px}
.strip::-webkit-scrollbar-thumb{background:#243033;border-radius:99px}
.thumb{position:relative;flex:0 0 auto;width:clamp(64px,6.4vw,84px);height:clamp(64px,6.4vw,84px);border-radius:10px;
  overflow:hidden;border:1px solid #263134;cursor:pointer;background:#0d1213;
  transition:transform .16s ease,border-color .16s,box-shadow .16s;filter:saturate(.75) brightness(.82);padding:0}
.thumb img{width:100%;height:100%;object-fit:cover;display:block}
.thumb:hover{transform:translateY(-3px) scale(1.03);filter:saturate(1) brightness(1);border-color:#3d4d4f}
.thumb.on{border-color:var(--gold);box-shadow:0 0 0 1px var(--gold),0 8px 22px -10px #f3c86266;filter:none}
.thumb span{position:absolute;bottom:0;left:0;right:0;font-size:9px;text-align:center;padding:2px 0;
  background:#000000a8;color:#e9e2d4}
.thumb .hb{position:absolute;top:3px;right:3px;width:6px;height:6px;border-radius:50%;background:var(--coral)}
footer{max-width:1180px;margin:0 auto;padding:0 clamp(14px,3vw,26px) 70px;color:#7e8783;font-size:12px}
footer h3{font-family:var(--disp);font-size:12px;letter-spacing:.2em;text-transform:uppercase;color:#9aa49e;margin:22px 0 8px}
footer p{margin:0 0 9px;max-width:96ch}
footer code,code{color:#cfd6cf;background:#101718;border:1px solid #1a2224;border-radius:5px;padding:1px 5px}
kbd{font-family:var(--mono);font-size:11px;background:#141c1e;border:1px solid #26302f;border-bottom-width:2px;
  border-radius:5px;padding:1px 6px;color:#dfe5de}
.kv{display:grid;grid-template-columns:auto 1fr;gap:4px 14px;font-size:12px;color:var(--muted)}
.kv b{color:var(--ink);font-weight:500}
/* index */
.hero{max-width:1180px;margin:0 auto;padding:clamp(26px,4vw,56px) clamp(14px,3vw,26px) 8px}
.hero h1{font-family:var(--disp);font-size:clamp(28px,4.6vw,54px);line-height:1.05;letter-spacing:-.03em;margin:0 0 14px}
.hero h1 em{font-style:normal;background:linear-gradient(92deg,var(--gold),#fff2cf 45%,var(--emerald));
  -webkit-background-clip:text;background-clip:text;color:transparent}
.hero p{color:#b9b3a7;max-width:74ch;font-size:clamp(13px,1.2vw,15px)}
.grid{max-width:1180px;margin:0 auto;padding:clamp(14px,2vw,24px) clamp(14px,3vw,26px) 20px;
  display:grid;gap:16px;grid-template-columns:repeat(auto-fit,minmax(300px,1fr))}
.gcard{display:block;text-decoration:none;background:linear-gradient(170deg,#121a1c,#0b1112 70%);
  border:1px solid var(--line);border-radius:18px;overflow:hidden;transition:transform .18s ease,border-color .18s,box-shadow .18s}
.gcard:hover{transform:translateY(-4px);border-color:#3c4a4a;box-shadow:0 20px 50px -30px #000}
.gcard .thumbwrap{position:relative;aspect-ratio:16/10;overflow:hidden;background:#0a0f10;
  filter:saturate(.8) brightness(.85);transition:filter .2s ease,transform .3s ease}
.gcard:hover .thumbwrap{filter:saturate(1.05) brightness(1);transform:scale(1.02)}
.gcard .thumbwrap img{width:100%;height:100%;object-fit:contain;display:block}
.gcard .body{padding:14px 16px 16px;display:grid;gap:8px}
.gcard h3{margin:0;font-family:var(--disp);font-size:clamp(16px,1.5vw,19px);letter-spacing:-.01em}
.gcard .sub{font-size:11.5px;color:var(--muted)}
.gcard .sans{font-size:12px;color:#d9d3c6;line-height:1.5}
.gcard .row{display:flex;gap:6px;flex-wrap:wrap;margin-top:2px}
.soon{opacity:.72}
.soon:hover{transform:none;border-color:var(--line);box-shadow:none}
.soon .thumbwrap{display:grid;place-items:center;background:#0c1213}
.soon .thumbwrap div{font-size:38px;opacity:.5}
"""

INDEX_JS = """
const cards=document.querySelectorAll('.gcard');
cards.forEach((c,i)=>{c.style.opacity=0;c.style.transform='translateY(10px)';
  setTimeout(()=>{c.style.transition='opacity .4s ease,transform .4s ease';c.style.opacity='';
  c.style.transform='';},60+i*70);});
"""


def _html(title: str, body: str, extra_css: str = "", extra_js: str = "") -> str:
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@400;500;700&family=Space+Grotesk:wght@500;700&display=swap" rel="stylesheet">
<style>{CSS}{extra_css}</style></head>
<body><div class="grain"></div>
{body}
<script>{extra_js}</script>
</body></html>"""


GAME_JS = """
const STATES = __DATA__;
const PLYMAP = __PLYMAP__;
const IMGBASE = __IMGBASE__;
const imgSrc = u => (typeof u === 'string' && u.charAt(0) === '@') ? IMGBASE + u.slice(1) : u;
const PLYP = PLYMAP.length - 1;
const PGN = __PGN__;
const GLYPH = {p:'♟',n:'♞',b:'♝',r:'♜',q:'♛',k:'♚'};
const FILES='abcdefgh';
const LAST = STATES.length-1;
const boardEl=document.getElementById('board'), sqEls={};
let idx=0, timer=null;
for(let rank=8;rank>=1;rank--)for(let f=0;f<8;f++){
  const file=FILES[f], sq=file+rank, d=document.createElement('div');
  d.className='sq '+(((f+rank)%2)?'d':'l'); d.dataset.sq=sq;
  if(rank===1){const c=document.createElement('span');c.className='coord f';c.textContent=file;d.appendChild(c);}
  if(f===0){const c=document.createElement('span');c.className='coord r';c.textContent=rank;d.appendChild(c);}
  boardEl.appendChild(d); sqEls[sq]=d;
}
function parseFen(fen){const out={};fen.split(' ')[0].split('/').forEach((row,i)=>{let file=0;
  for(const ch of row){ if(/\\d/.test(ch)) file+=+ch; else { out[FILES[file]+(8-i)]=ch; file++; } }});return out;}
function counts(fen){const c={w:{},b:{}};for(const p in parseFen(fen)){const ch=parseFen(fen)[p];
  const col=ch===ch.toUpperCase()?'w':'b';c[col][ch.toLowerCase()]=(c[col][ch.toLowerCase()]||0)+1;}return c;}
function material(fen){const c={w:0,b:0},v={p:1,n:3,b:3,r:5,q:9,k:0};
  const pos=parseFen(fen);for(const sq in pos){const ch=pos[sq];c[ch===ch.toUpperCase()?'w':'b']+=v[ch.toLowerCase()];}return c;}
function render(i,animate){
  const s=STATES[i], pos=parseFen(s.fen);
  for(const sq in sqEls){const el=sqEls[sq];el.querySelectorAll('.pc').forEach(n=>n.remove());
    el.classList.toggle('hl',sq===s.from);el.classList.toggle('hl2',sq===s.to);
    const ch=pos[sq];
    if(ch){const p=document.createElement('span');p.className='pc '+(ch===ch.toUpperCase()?'w':'b');
      p.textContent=GLYPH[ch.toLowerCase()];if(animate&&sq===s.to)p.classList.add('pop');el.appendChild(p);}}
  document.getElementById('frame').src=imgSrc(s.img);
  document.getElementById('frN').textContent=s.frame;
  document.getElementById('frT').textContent=s.t.toFixed(2);
  document.getElementById('handNote').hidden=!s.hand;
  document.getElementById('fen').textContent=s.fen;
  document.getElementById('counter').textContent='ply '+(s.ply||0)+'/'+PLYP;
  const sc=document.getElementById('scrub');sc.value=i;sc.style.setProperty('--p',(i/LAST*100)+'%');
  const now=document.getElementById('nowsan');
  now.innerHTML = i===0 ? '<span class="plyn">start</span><span>Initial position</span>'
    : '<span class="plyn">'+s.num+(s.color==='w'?'.':'...')+'</span><span>'+s.san+'</span>'
      +(s.san.includes('#')?'<span class="tag">mate</span>':s.san.includes('+')?'<span class="tag">check</span>':'')
      +(s.conf<0.82?'<span class="tag warn">low match '+(s.conf*100).toFixed(0)+'%</span>':'');
  document.getElementById('comment').textContent=s.comment||'';
  const m=material(s.fen), cw=Object.values(counts(s.fen).w).reduce((a,b)=>a+b,0),
        cb=Object.values(counts(s.fen).b).reduce((a,b)=>a+b,0);
  document.getElementById('mats').innerHTML=
    '<span class="mat">White <b>'+cw+'</b> pieces · <b>'+(m.w-m.b>0?'+':'')+(m.w-m.b)+'</b></span>'+
    '<span class="mat">Black <b>'+cb+'</b> pieces</span>'+
    '<span class="mat">captured <b>'+(32-cw-cb)+'</b></span>';
  document.querySelectorAll('#mvtable td[data-ply]').forEach(td=>td.classList.toggle('cur',+td.dataset.ply===(s.ply||0)));
  document.querySelectorAll('.thumb').forEach((t,k)=>{t.classList.toggle('on',k===i);
    if(k===i&&t.parentElement){const st=t.parentElement,left=t.offsetLeft-st.clientWidth/2+t.offsetWidth/2;
      if(left>st.scrollLeft+8||left<st.scrollLeft-8) st.scrollTo({left,behavior:'smooth'});}});
}
function go(i,animate){idx=Math.max(0,Math.min(LAST,i));render(idx,animate!==false);}
(function(){const t=document.getElementById('mvtable'),n=Math.ceil(PLYP/2);
 for(let k=1;k<=n;k++){const tr=document.createElement('tr');
  tr.innerHTML='<td class="n">'+k+'.</td>';
  [(k-1)*2+1,(k-1)*2+2].forEach(ply=>{const td=document.createElement('td');
   if(ply<=PLYP&&PLYMAP[ply]>=0){td.dataset.ply=ply;const step=PLYMAP[ply],s=STATES[step];
    td.innerHTML='<button class="mvbtn"><span class="san">'+s.san+'</span><span class="t">'
      +(s.t!==null?s.t.toFixed(1)+'s':'')+'</span></button>';
    td.querySelector('button').addEventListener('click',()=>{stop();go(step);});}
   tr.appendChild(td);});
  t.appendChild(tr);}})();
(function(){const strip=document.getElementById('strip');
 STATES.forEach((s,i)=>{const d=document.createElement('button');d.className='thumb';
  d.title=(i?s.san:'start');d.innerHTML='<img loading="lazy" src="'+imgSrc(s.img)+'" alt=""><span>'+(i?s.san:'start')+'</span>'+(s.hand?'<i class="hb"></i>':'');
  d.addEventListener('click',()=>{stop();go(i);});strip.appendChild(d);});})();
function stop(){if(timer){clearInterval(timer);timer=null;document.getElementById('play').textContent='▶ Play';}}
function play(){if(timer){stop();return;}if(idx>=LAST)go(0,false);
 document.getElementById('play').textContent='⏸ Pause';
 timer=setInterval(()=>{if(idx>=LAST){stop();return;}go(idx+1);},1150);}
document.getElementById('play').addEventListener('click',play);
document.getElementById('next').addEventListener('click',()=>{stop();go(idx+1);});
document.getElementById('prev').addEventListener('click',()=>{stop();go(idx-1);});
document.getElementById('first').addEventListener('click',()=>{stop();go(0);});
document.getElementById('last').addEventListener('click',()=>{stop();go(LAST);});
document.getElementById('scrub').addEventListener('input',e=>{stop();go(+e.target.value);});
document.addEventListener('keydown',e=>{
 if(e.key==='ArrowRight'){e.preventDefault();stop();go(idx+1);}
 else if(e.key==='ArrowLeft'){e.preventDefault();stop();go(idx-1);}
 else if(e.key===' '){e.preventDefault();play();}
 else if(e.key==='Home'){e.preventDefault();stop();go(0);}
 else if(e.key==='End'){e.preventDefault();stop();go(LAST);}});
function dl(){const a=document.createElement('a');
 a.href=URL.createObjectURL(new Blob([PGN],{type:'application/x-chess-pgn'}));
 a.download=document.body.dataset.slug+'.pgn';a.click();URL.revokeObjectURL(a.href);}
const dlBtn=document.getElementById('dl'); if(dlBtn) dlBtn.addEventListener('click',function(e){e.preventDefault();dl();});
const dl2=document.getElementById('dl2'); if(dl2) dl2.addEventListener('click',function(e){e.preventDefault();dl();});
const cp=document.getElementById('copy');
if(cp) cp.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(
  document.getElementById('fen').textContent);cp.textContent='✓ copied';}
  catch{cp.textContent='✗ failed';}setTimeout(()=>cp.textContent='⧉ Copy FEN',1200);});
const start=parseInt((location.hash||'').replace('#',''),10);
render(Number.isFinite(start)?Math.max(0,Math.min(LAST,start)):0,false);
window.addEventListener('hashchange',()=>{const h=parseInt((location.hash||'').replace('#',''),10);
 if(Number.isFinite(h)){stop();go(h);}});
"""


def render_game(meta: dict, states: list[dict], pgn: str, out_path: str, back_href: str = "../index.html"):
    data = json.dumps(states, ensure_ascii=False)
    badges = "".join(f'<span class="badge{cls}">{txt}</span>' for txt, cls in meta.get("badges", []))
    kv = "".join(f"<div>{k}</div><b>{v}</b>" for k, v in meta.get("facts", []))
    rows = "".join(f"<div>{k}</div><b>{v}</b>" for k, v in meta.get("analysis_facts", []))
    body = f"""
<header><div class="hrow">
  <a class="logo" href="{back_href}">♞ <span>{meta.get('site_title', 'chessv')}</span></a>
  <span class="sub">{meta.get('title', '')}</span>
  <span class="badge">{meta.get('moves', '?')} moves</span>
  <span class="badge">{meta.get('duration', '?')}</span>
  <span class="badge g">{meta.get('result_label', '*')}</span>
  <span class="spacer"></span>
  <a class="btn" href="{meta.get('pgn_href', '#')}">↓ PGN</a>
  <button class="btn gold" id="play">▶ Play</button>
</div></header>
<main data-slug="{meta.get('slug', 'game')}">
  <section class="board-wrap">
    <div class="board-shell"><div class="board" id="board"></div></div>
    <div class="controls">
      <button class="btn" id="first" title="First (Home)">⏮</button>
      <button class="btn" id="prev" title="Back (←)">◀</button>
      <button class="btn" id="next" title="Forward (→)">▶</button>
      <button class="btn" id="last" title="Last (End)">⏭</button>
      <input id="scrub" type="range" min="0" max="{len(states) - 1}" step="1" value="0">
      <span class="counter" id="counter">ply 0/{len(states) - 1}</span>
    </div>
    <div class="card">
      <h2>Now</h2>
      <div class="nowsan" id="nowsan"><span class="plyn">start</span><span>Initial position</span></div>
      <p class="comment" id="comment"></p>
      <div class="mats" id="mats"></div>
    </div>
  </section>
  <section class="panel">
    <div class="card">
      <h2>Video frame</h2>
      <div class="framewrap"><img id="frame" alt="frame from the video"></div>
      <div class="fcap"><span>frame <b id="frN"></b> / {meta.get('n_frames', '?')}</span><span>t = <b id="frT"></b> s</span></div>
      <div class="note" id="handNote" hidden>⚠ a hand was over the board in this frame — the moving piece may be partly covered.</div>
    </div>
    <div class="card">
      <h2>Score</h2>
      <table class="mv" id="mvtable"></table>
    </div>
    <div class="card">
      <h2>Position</h2>
      <div class="fen" id="fen"></div>
      <div class="mini"><button class="btn" id="copy">⧉ Copy FEN</button>
        <a class="btn" href="{meta.get('pgn_href', '#')}">↓ PGN</a></div>
    </div>
    <div class="card">
      <h2>Game info</h2>
      <div class="kv">{kv}</div>
    </div>
  </section>
</main>
<section class="stripwrap">
  <div class="striplbl">Video frames <span>· click to jump · <i class="dotwarn"></i> hand in frame</span></div>
  <div class="strip" id="strip"></div>
</section>
<footer>
  <h3>How this was read off the video</h3>
  <p>{meta.get('how', '')}</p>
  <div class="kv" style="margin-top:10px">{rows}</div>
  <h3>Controls</h3>
  <p><kbd>←</kbd> <kbd>→</kbd> step · <kbd>space</kbd> play/pause · <kbd>Home</kbd> / <kbd>End</kbd> jump ·
     click a move or a frame.</p>
</footer>
"""
    plymap = [-1] * (max((st.get("ply") or 0) for st in states) + 1)
    for i, st in enumerate(states):
        p = st.get("ply") or 0
        if 0 <= p < len(plymap):
            plymap[p] = i
    js = (GAME_JS.replace("__DATA__", data)
                 .replace("__PLYMAP__", json.dumps(plymap))
                 .replace("__IMGBASE__", json.dumps(meta.get("img_base", "")))
                 .replace("__PGN__", json.dumps(pgn)))
    html = _html(meta.get("page_title", "chess from video"), body, extra_js=js)
    os.makedirs(os.path.dirname(out_path) or ".", exist_ok=True)
    with open(out_path, "w") as f:
        f.write(html)
    return out_path


def render_index(site: dict, games: list[dict], out_path: str):
    cards = []
    for g in games:
        if g.get("soon"):
            cards.append(f"""
<a class="gcard soon" href="#"><div class="thumbwrap"><div>♟</div></div>
  <div class="body"><h3>{g['title']}</h3><div class="sub">{g.get('sub','')}</div>
  <div class="sans">{g.get('sans','video not uploaded yet')}</div>
  <div class="row"><span class="badge v">coming soon</span></div></div></a>""")
            continue
        thumb = g['img'] if str(g['img']).startswith(("data:", "img/", "http")) \
            else "data:image/jpeg;base64," + str(g['img'])
        cards.append(f"""
<a class="gcard" href="{g['href']}">
  <div class="thumbwrap"><img loading="lazy" src="{thumb}" alt=""></div>
  <div class="body">
    <h3>{g['title']}</h3>
    <div class="sub">{g.get('sub','')}</div>
    <div class="sans">{g.get('sans','')}</div>
    <div class="row"><span class="badge">{g.get('moves','?')} moves</span>
      <span class="badge g">{g.get('result','*')}</span>
      <span class="badge v">{g.get('accuracy','')}</span></div>
  </div></a>""")
    body = f"""
<header><div class="hrow">
  <a class="logo" href="./index.html">♞ <span>{site['title']}</span></a>
  <span class="badge">{site.get('version','')}</span>
  <span class="spacer"></span>
  <a class="btn" href="{site.get('repo','#')}">GitHub ↗</a>
</div></header>
<section class="hero">
  <h1>{site['headline']}</h1>
  <p>{site['blurb']}</p>
</section>
<section class="grid">{''.join(cards)}</section>
<footer>
  <h3>Add your own</h3>
  <p>Drop a top-down video in <code>games/</code> and run
     <code>python -m chessv run games/your-video.mp4 --slug your-game</code>.
     The board corners are found automatically; if detection fails, click them once in
     <code>calibrate.html</code> and pass <code>--corners</code>.</p>
  <h3>What is automatic</h3>
  <p>Everything downstream of the corners: rectification, per-square occupancy and piece colour over time,
     hand/occlusion rejection, stable-state segmentation, threshold and board-orientation calibration against the
     starting position, and the move inference itself (beam search over legal moves, verified by
     <code>python-chess</code>). Moves the pipeline is unsure about are flagged in the viewer instead of being hidden.</p>
</footer>
"""
    html = _html(site["headline"], body, extra_js=INDEX_JS)
    with open(out_path, "w") as f:
        f.write(html)
    return out_path
