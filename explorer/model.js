'use strict';
const $=s=>document.querySelector(s);
let he=false,online=false,liveTag='',d=null;
const appLive=$('#data').textContent==='null';
const t=(en,il)=>he?il:en;
const esc=v=>String(v??'').replace(/[&<>"']/g,k=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[k])).replace(/\r/g,'&#13;');
const bdi=v=>'<bdi>'+esc(v)+'</bdi>';
const num=v=>v.toLocaleString('en-US');
const amount=(v,singular,plural,heSingle,hePlural)=>v===1?t('1 '+singular,heSingle):num(v)+' '+t(plural,hePlural);
const excerpts=n=>amount(n,'excerpt','excerpts','קטע אחד','קטעים');
const insights=n=>amount(n,'insight','insights','תובנה אחת','תובנות');
const clamp=(x,a,b)=>Math.max(a,Math.min(b,x));
const fold=v=>String(v??'').normalize('NFKD').toLowerCase().replace(/\p{M}/gu,'').replace(/\s+/g,' ').trim();
const shorten=(s,l=60)=>Array.from(s).length<=l?s:Array.from(s).slice(0,l-1).join('').trimEnd()+'…';
const iconPaths={
  subtitles:'M2 4h20v16H2zM10 10H6v4h4M18 10h-4v4h4',
  map:'M9 5a3 3 0 1 0 0 .01M21 10a3 3 0 1 0 0 .01M12 19a3 3 0 1 0 0 .01M8.8 6.1l6.4 2.7M6.5 8l2 8m2.5 1 5-5',
  book:'M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5Q17 3 12 6v14',
  voices:'M3 11v2m3-6v10m3-14v18m3-13v8m3-11v14m3-10v6m3-4v2',
  help:'M22 12a10 10 0 1 1 0-.01M9.3 9a2.8 2.8 0 0 1 5.5.5c0 2.4-2.8 2.4-2.8 4.5m0 3h.01',
  find:'M18 10a8 8 0 1 1 0-.01M16 16l5 5',fit:'M3 9V4h5m8 0h5v5m0 6v5h-5M8 20H3v-5M15 12a3 3 0 1 1 0-.01',
  side:'M3 4h18v16H3zM14 4v16',back:'M14 6l-6 6 6 6',next:'M10 6l6 6-6 6',plus:'M12 5v14M5 12h14',minus:'M5 12h14',close:'M6 6l12 12M18 6 6 18',
  arrow:'M4 12h15M13 6l6 6-6 6',up:'M6 15l6-6 6 6',down:'M6 9l6 6 6-6',play:'M6 4l13 8-13 8z',pause:'M7 5v14M17 5v14',
  path:'M7 6a2.5 2.5 0 1 1 0-.01M17 18a2.5 2.5 0 1 0 0-.01M7 6h9a3 3 0 0 1 0 6H8a3 3 0 0 0 0 6h9',
  spark:'M12 2q0 10 10 10-10 0-10 10 0-10-10-10 10 0 10-10zM20 2v5m-2.5-2.5h5',
  sound:'M3 10v4h4l5 4V6l-5 4zM16 9q3 3 0 6m3-9q6 6 0 12',
  clock:'M22 12a10 10 0 1 1 0-.01M12 6v6l4 3',ext:'M14 4h6v6M20 4 9 15M10 5H4v15h15v-6',
  compass:'M21 12a9 9 0 1 1 0-.01M8 16l2-6 6-2-2 6z',
  layers:'M12 3 1 9l11 6 11-6zM2 13l10 5 10-5M2 17l10 5 10-5',link:'M10 13a4 4 0 0 0 6 0l4-4a4 4 0 0 0-6-6l-2 2M14 11a4 4 0 0 0-6 0l-4 4a4 4 0 0 0 6 6l2-2',
  home:'M3 10l9-7 9 7v11h-6v-7H9v7H3z',wave:'M2 12h5l2-7 4 14 3-9 2 2h4',
  rewind:'M4 5v14M19 5 7 12l12 7z',dot:'M15 12a3 3 0 1 1 0-.01',end:'M20 5v14M5 5l12 7-12 7z',
};
function icon(k,n=17){
 if(he&&['back','next'].includes(k))k=k==='back'?'next':'back';
 return '<svg viewBox="0 0 24 24" width="'+n+'" height="'+n+'" fill="'+(k==='play'?'currentColor':'none')+'" stroke="currentColor" stroke-width="'+(k==='pause'?3.6:1.65)+'" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="'+iconPaths[k]+'"/></svg>';
}
const attr=(k,id='')=>' data-act="'+k+'" data-id="'+esc(id)+'"';
const btn=(k,label,id='',cls='',extra='')=>'<button class="'+cls+'"'+attr(k,id)+' '+extra+'>'+label+'</button>';
const hint=x=>'aria-label="'+esc(x)+'" title="'+esc(x)+'"';
const ib=(k,name,txt,id='',extra='')=>btn(k,icon(name),id,'square',hint(txt)+' '+extra);
const pressed=x=>'aria-pressed="'+!!x+'"';
const opt=(v,label,sel)=>'<option value="'+esc(v)+'"'+(v===sel?' selected':'')+'>'+esc(label)+'</option>';
const tone=(node)=>(node?.color||'#9dd7f2');
const dot=(node,extra='')=>'<i class="spot '+extra+'" data-tone="'+tone(node)+'"></i>';
function paintDOM(el){for(const x of el.querySelectorAll('[data-tone]'))x.style.setProperty('--tone',x.dataset.tone)}
const labels={action:['Proposed action','פעולה מוצעת'],note:['Note','הערה'],vision:['Vision','חזון'],observation:['Observation','תצפית'],idea:['Idea','רעיון'],belief:['Perspective','עמדה'],decision:['Decision to check','החלטה לבדיקה'],question:['Question','שאלה']};
const kind=n=>n.type==='topic'?t('Topic','נושא'):n.type==='source'?t('Excerpt','קטע'):n.nav?t('Index heading','כותרת ניווט'):t(...(labels[n.kind]||labels.note));
const font='-apple-system, BlinkMacSystemFont, "Segoe UI", Arial, sans-serif';
const palette=['#9ac6ff','#ffbd78','#65d8c4','#dd9afd','#a3d585','#ff91a4','#97a3ff','#7bd6fc','#f9d680','#b2aadf','#75d4ae','#ff996f','#e1a6cd','#b7d0e7','#dce2a5'];
const S={mode:'map',tab:'topics',selection:null,point:0,span:0,rate:600,playing:false,route:null,trace:false,around:null,trail:[],max:18,drawer:false,focus:null,filter:'',voice:null,hover:null};
const phone=()=>matchMedia('(max-width:780px)').matches;
const reduce=()=>matchMedia('(prefers-reduced-motion:reduce)').matches;
let wallTime,wallDate,calendar;
function formats(){
 const zone=d.zone;
 wallTime=new Intl.DateTimeFormat('en-GB',{timeZone:zone,hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
 wallDate=new Intl.DateTimeFormat(he?'he-IL':'en-GB',{timeZone:zone,day:'numeric',month:'short'});
 calendar=new Intl.DateTimeFormat('sv-SE',{timeZone:zone,day:'2-digit',month:'2-digit',year:'numeric'});
}
const when=a=>wallTime.format(a);
const stamp=a=>wallDate.format(a);
const asDay=a=>calendar.format(a);
const clockLabel=a=>'<bdi dir="ltr">'+when(a)+'</bdi>';
const period=(x,y)=>stamp(x)+(asDay(x)===asDay(y)?'':' – '+stamp(y));
const elapsed=x=>Math.floor(x/36e5)+t('h ',' ש׳ ')+Math.floor(x%36e5/60000)+t('m',' דק׳');
const at=id=>d.nodes.get(id);
const ancestors=n=>{const out=[];for(;n&&out.length<20;n=n.parent)out.unshift(n);return out};
function graph(raw){
 const nodes=new Map(),topics=[],entries=[],sources=[],voices=new Map(),sessionSet=new Set(),projects=new Set();
 const node=(id,type,title,more)=>{
  const a={id,type,title,links:[],members:[],kids:[],cards:[],primary:[],refs:[],active:false,parent:null,x:0,y:0,...more};
  a.index=nodes.size;nodes.set(id,a);return a;
 };
 function edge(a,b,r){
  if(!a||!b||a===b)return;
  a.links.push([b,r]);b.links.push([a,r]);
 }
 for(const [id,title,p] of raw.paths)topics.push(node(id,'topic',title,{p,sets:new Set()}));
 for(const a of topics){
  const parent=topics[a.p];if(!parent)continue;
  a.parent=parent;parent.kids.push(a);edge(a,parent,'hierarchy');
 }
 for(const [id,time,len,text,rev,verified,anchor,session,checks,audio,speaker] of raw.sources){
  const a=node(id,'source',text,{time,end:time+len,len,rev,verified,anchor,session,checks,audio,speaker,si:sources.length,vm:new Map(),total:0});
  sessionSet.add(session);
  for(const [who,why,n] of checks){
   a.total+=n;
   if(who){
    a.vm.set(who,(a.vm.get(who)||0)+n);
    if(!voices.has(who))voices.set(who,{name:who,rows:[],n:0});
    voices.get(who).n+=n;
   }
  }
  for(const who of a.vm.keys())voices.get(who).rows.push(a);
  a.refs=[a];sources.push(a);
 }
 for(const [id,k,h,s,project,relevance,status,nav,paths,ids,archive,proof] of raw.entries){
  const a=node(id,'entry',h||s,{kind:k,summary:s,headline:h,project,relevance,status,nav,archive,proof,parents:paths.map(i=>topics[i]),ei:entries.length,related:[]});
  entries.push(a);
  a.refs=ids.map(i=>sources[i]).filter(Boolean);
  a.parent=a.parents[0];
  if(project)projects.add(project);
  for(const p of a.parents){
   p.members.push(a);edge(a,p,'topic');
   for(const level of ancestors(p)){
    if(!nav)level.cards.push(a);
    for(const r of a.refs)level.sets.add(r);
   }
  }
  for(const s0 of a.refs){
   s0.members.push(a);edge(a,s0,'citation');
   if(!s0.parent||nav)s0.parent=a;
  }
 }
 for(const a of sources)if(a.parent)a.parent.primary.push(a);
 for(const a of topics){
  a.refs=Array.from(a.sets).sort((x,y)=>x.time-y.time);a.cards=[...new Set(a.cards)];
  delete a.sets;
 }
 for(const a of topics)a.kids.sort((x,y)=>y.refs.length-x.refs.length||x.index-y.index);
 const records=[];
 for(const [i,r,j] of raw.edges){
  const a=entries[i],b=entries[j];if(!a||!b)continue;
  records.push([a,b,r]);a.related.push([b,r,true]);b.related.push([a,r,false]);edge(a,b,r);
 }
 const roots=topics.filter(x=>!x.parent).sort((a,b)=>b.refs.length-a.refs.length||a.index-b.index);
 const hubs=[...roots],chief=roots[0];
 if(chief?.refs.length>sources.length*.34&&chief.kids.length>=3){
  hubs.push(...chief.kids.filter(k=>k.refs.length>sources.length*.017).slice(0,8));
 }
 const groups=[...hubs].sort((a,b)=>(b===chief)-(a===chief)||b.refs.length-a.refs.length||a.index-b.index);
 groups.forEach((n,i)=>{n.hub=true;n.color=palette[i%palette.length];n.order=i});
 function inherit(n){
  if(n.parent&&!n.hub)n.color=n.parent.color;
  n.color||=palette[0];n.group=n.hub?n:n.parent?.group;
  for(const k of n.kids)inherit(k);
 }
 for(const r of roots)inherit(r);
 for(const a of [...entries,...sources]){a.group=a.parent?.group;a.color=tone(a.parent)}
 const vectors=raw.vectors.map(([refs,base64])=>{
  const vec=Int8Array.from(atob(base64),c=>c.charCodeAt(0)),norm=Math.sqrt(vec.reduce((s,x)=>s+x*x,0));
  const v={rows:refs.map(i=>sources[i]),vec,norm};
  for(const r of v.rows)r.vec=v;
  return v;
 });
 const start=sources[0]?.time||0, end=sources.reduce((r,s)=>Math.max(r,s.end),start+1);
 return {nodes,topics,entries,sources,records,groups,roots,vectors,voices,sessionSet,projects,zone:raw.zone,start,end,insights:entries.filter(e=>!e.nav)};
}
function bounds(){
 return [S.span?Math.max(d.start,S.point-S.span):d.start,S.point];
}
function active(){
 const [low,high]=bounds();
 let ns=0,nc=0,nt=0;
 for(const a of d.sources){
  a.active=a.time<=high&&a.end>=low&&(!S.voice||a.vm.has(S.voice));
  if(a.active)ns++;
 }
 for(const a of d.entries){
  a.hits=0;for(const r of a.refs)if(r.active)a.hits++;
  a.active=a.hits>0;
  if(a.active&&!a.nav)nc++;
 }
 for(const a of d.topics){
  a.hits=0;for(const r of a.refs)if(r.active)a.hits++;
  a.active=a.hits>0;
  if(a.active)nt++;
 }
 d.count={ns,nc,nt};
}
function nearest(row){
 if(!row.vec)return [];
 const a=row.vec,y=[];
 for(const b of d.vectors){
  if(a===b||!b.rows.length||b.vec.length!==a.vec.length||b.rows.some(z=>!z.active))continue;
  const first=b.rows[0],last=b.rows[b.rows.length-1];
  if(first.session===row.session&&first.time<row.end+30000&&last.end>row.time-30000)continue;
  let v=0;for(let i=0;i<a.vec.length;i++)v+=a.vec[i]*b.vec[i];
  y.push({row:first,cos:v/(a.norm*b.norm)});
 }
 return y.sort((a,b)=>b.cos-a.cos).slice(0,6);
}
function pathBetween(start,end){
 const prev=new Map([[start,null]]),q=[start];
 for(let i=0;i<q.length&&!prev.has(end);i++){
  const v=q[i];
  for(const [u,r] of v.links){
   if(prev.has(u)||!u.active)continue;
   prev.set(u,[v,r]);q.push(u);
  }
 }
 if(!prev.has(end))return null;
 const route=[{n:end}];let u=end;
 while(u!==start){
  const [v,r]=prev.get(u);route.unshift({n:v,r});u=v;
 }
 return route;
}
