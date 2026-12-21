'use strict';
(()=>{
const $=s=>document.querySelector(s);
const data=JSON.parse($('#brief').textContent);
$('#brief').remove();
const sources=new Map(data.sources.map(s=>[s.anchor,s]));
const notes=new Map(data.cards.map(c=>[c.number,c]));
const roots=[],tree=[],folders=new Map(),projects=[],days=new Map(),hours=new Map();
const cards=[...notes.values()];
const kinds={
  action:['משימה מוצעת','Proposed action'],decision:['החלטה לבדיקה','Decision to confirm'],
  vision:['חזון','Vision'],question:['שאלה','Question'],idea:['רעיון','Idea'],
  observation:['תצפית','Observation'],belief:['עמדה מיוחסת','Attributed belief'],note:['הערה','Note']
};
const icons={
  left:'m15 5-7 7 7 7', right:'m9 5 7 7-7 7', down:'m5 9 7 7 7-7',
  open:'M6 18 18 6M7 6h11v11',search:'M16 16 21 21 M18 10a8 8 0 1 1-16 0 8 8 0 1 1 16 0',
  link:'M10 13a5 5 0 0 0 7 .2l3-3a5 5 0 0 0-7-7l-1.5 1.5 M14 11a5 5 0 0 0-7-.2l-3 3a5 5 0 0 0 7 7l1.5-1.5',
  lock:'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  branch:'M6 4v12q0 3 3 3h8M6 6q0 3 3 3h7M15 6l3 3-3 3M15 16l3 3-3 3',
  close:'M6 6l12 12M6 18 18 6',sun:'M2 17h20M6 17a6 6 0 0 1 12 0M12 4v3M3 9l2 2M21 9l-2 2M6 21h12',
  moon:'M20 14A9 9 0 0 1 10 3a9 9 0 1 0 10 11Z',
  back:'M9 5 3 11l6 6M4 11h10q7 0 7 8',volume:'M3 10v4h4l5 4V6l-5 4H3M16 8q5 4 0 8M19 5q7 7 0 14'
};
const icon=(name,size=18)=>'<svg aria-hidden="true" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[name]+'"/></svg>';
const esc=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])).replace(/\r/g,'&#13;');
const bdi=x=>'<bdi>'+esc(x)+'</bdi>';
const pad=n=>String(n).padStart(2,'0');
const fold=x=>x.normalize('NFKD').replace(/\p{M}/gu,'').toLowerCase();
const delta=(a,b)=>a.start-b.start||a.anchor-b.anchor;
const stop=s=>s.end??s.start;
const push=(map,key,value)=>{if(!map.has(key))map.set(key,new Set());map.get(key).add(value)};
let en=false;
const t=(he,eng)=>en?eng:he;
const name=k=>t(...kinds[k]);
const option=(v,text,current)=>'<option value="'+esc(v)+'"'+(v===current?' selected':'')+'>'+esc(text)+'</option>';
const attr=(act,v='')=>' data-act="'+act+'" data-v="'+v+'"';
const btn=(act,value,text,cls='',extra='')=>'<button class="'+cls+'"'+attr(act,value)+extra+'>'+text+'</button>';
const label=x=>' aria-label="'+esc(x)+'"';
const pressed=bool=>' aria-pressed="'+String(bool)+'"';
const fmtClock=new Intl.DateTimeFormat('en-GB',{timeZone:data.zone,hourCycle:'h23',hour:'2-digit',minute:'2-digit'});
const clock=at=>fmtClock.format(at);
const precise=at=>clock(at)+':'+pad(new Date(at).getUTCSeconds())+(at%1000?'.'+String(at%1000).padStart(3,'0'):'');
const dateFormat=new Intl.DateTimeFormat('sv',{timeZone:data.zone,year:'numeric',month:'2-digit',day:'2-digit'});
const dayKey=at=>dateFormat.format(at);
const date=(d,long=false)=>new Intl.DateTimeFormat(en?'en-GB':'he-IL',{
  timeZone:'UTC',weekday:long?'long':undefined,year:'numeric',month:long?'long':'short',day:'numeric'
}).format(new Date(d+'T12:00:00Z'));
function pathId(path){
  let parent=null;
  for(let i=0;i<path.length;i++){
    const key=JSON.stringify(path.slice(0,i+1));
    if(!folders.has(key)){
      const node={id:tree.length,name:path[i],parent,depth:i,children:[],all:new Set(),direct:new Set()};
      tree.push(node);folders.set(key,node);(parent?parent.children:roots).push(node);
    }
    parent=folders.get(key);
  }
  return parent;
}
for(const c of cards){
  c.proof=c.cites.map(anchor=>sources.get(anchor)).sort(delta);
  c.start=c.proof[0].start;
  c.end=c.proof.reduce((max,s)=>Math.max(max,stop(s)),c.start);
  c.days=new Set(c.proof.map(s=>s.day));
  c.ends=dayKey(c.end);
  for(const d of c.days)push(days,d,c);
  for(const s of c.proof)push(hours,s.hour,c);
  c.leaves=c.topics.map(pathId);
  for(const leaf of c.leaves){
    leaf.direct.add(c);
    for(let p=leaf;p;p=p.parent)p.all.add(c);
  }
  if(c.project&&!projects.includes(c.project))projects.push(c.project);
  c.next=[];
}
for(const c of cards)for(const n of c.prior)notes.get(n).next.push(c.number);
projects.sort((a,b)=>a.localeCompare(b));
const dates=[...days.keys()].sort();
const busiest=dates.reduce((a,b)=>days.get(a).size>days.get(b).size?a:b);
const allDays='*', defaults={day:busiest,topic:-1,kind:'',project:'',hour:-1,q:'',order:'time',page:0};
const cov=data.coverage,seconds=Math.floor(cov.ms/1000);
const duration=Math.floor(seconds/3600)+':'+pad(Math.floor(seconds/60)%60)+':'+pad(seconds%60);
const perPage=16,trail=[];
let state={...defaults},outlineOpen=false,visible=[],selected=null;
let expanded=new Map(),linked=new Set(),queryTimer;
function sourceScope(c){
  return c.proof.filter(s=>(state.day===allDays||s.day===state.day)&&(state.hour<0||s.hour===state.hour));
}
function searchMatch(c,q){
  if(!q)return true;
  c.search??=fold([c.title,c.body,c.project,...c.topics.flat()].join('\n'));
  if(c.search.includes(q))return true;
  return c.proof.some(s=>{
    s.search??=fold([s.text,s.originalText,s.speaker].join('\n'));
    return s.search.includes(q);
  });
}
function related(c){
  if(c.related)return c.related;
  const explicit=new Set([c.number,...c.prior,...c.next]);
  const shared=new Map();
  for(const leaf of c.leaves)for(const other of leaf.direct){
    if(!explicit.has(other.number)&&!shared.has(other.number))shared.set(other.number,leaf.name);
  }
  c.related=[...shared].sort(([a],[b])=>Math.abs(notes.get(a).start-c.start)-Math.abs(notes.get(b).start-c.start)).slice(0,4);
  return c.related;
}
function mark(){
  let ticks='';
  for(let i=0;i<24;i++)ticks+='<path d="M24 1v'+(i%3===0?5:2)+'" transform="rotate('+i*15+' 24 24)"/>';
  return '<svg width="43" height="43" viewBox="0 0 48 48" aria-hidden="true"><g stroke="currentColor" stroke-width="1.4">'+ticks+'</g>'+
    '<circle cx="24" cy="24" r="16" fill="none" stroke="currentColor"/>'+
    '<g transform="rotate(24 24 24)"><path fill="currentColor" d="M24 44 19 27 7 24l12-3 5-17 5 17 12 3-12 3Z"/>'+
    '<path fill="#dc633a" d="M19 24 24 4l5 20Z"/><circle cx="24" cy="24" r="2.3" fill="#fffdf7"/></g></svg>';
}
function atlasLink(content,anchor,cls=''){
  const target=(anchor?t('פתיחת קטע מקור','Open source excerpt')+' #e-'+anchor:t('מפת אטלס','Atlas map'))+
    ' · '+t('בלשונית חדשה','New tab');
  return '<a class="'+cls+'" href="'+esc(data.atlas)+(anchor?'#e-'+anchor:'')+'" target="_blank" rel="noopener noreferrer"'+
    label(target)+'>'+content+icon('open',16)+'</a>';
}
function mast(){
  document.documentElement.dir=en?'ltr':'rtl';
  document.documentElement.lang=en?'en':'he';
  document.title=t('אטלס · יומן השיחות','Atlas · Conversation journal');
  $('#mast').innerHTML=btn('skip','',t('דילוג להערות','Skip to notes'),'skip')+
    '<div class="brand">'+mark()+'<b>'+t('אטלס','Atlas')+'</b><span>'+t('יומן השיחות','Conversation journal')+'</span></div>'+
    '<nav><small>'+icon('lock',14)+t('עותק פרטי','Private copy')+'</small>'+
    atlasLink(t('למפה','Atlas map'),null,'map-link')+btn('language','',t('EN','עב'),'lang',label(t('English','עברית'))+' lang="'+t('en','he')+'"')+'</nav>';
  $('#colophon').innerHTML='<strong>'+t('כיסוי הקובץ כולו','Whole snapshot coverage')+'</strong><span>'+cov.sessions+' '+t('הקלטות','recordings')+' · '+cov.rows+' '+t('קטעי תמליל','excerpts')+' · '+sources.size+' '+t('קטעים שצוטטו','cited excerpts')+'</span>'+
    (cov.ms?'<span>'+t('משך קטעים משוער','Estimated excerpt time')+' '+bdi(duration)+'</span>':'')+
    '<small>'+t('הזמנים משוערים. משכי הקטעים מחושבים בלי לספור חפיפה פעמיים בכל הקלטה. אין כאן מדידה של אורך ההקלטות. מספרי הקולות שייכים להקלטה אחת בלבד.','Time estimates combine excerpt intervals once per recording. Full audio duration is unknown. Voice labels apply to one recording only.')+'</small>';
}
function issue(){
  const at=dates.indexOf(state.day);
  const current=state.day===allDays?t('כל הימים','All days'):date(state.day,true);
  const daySelect='<label class="date-pick"><span>'+esc(current)+icon('down',22)+'</span><select id="day"'+label(t('בחירת יום','Choose day'))+'>'+
    dates.map(d=>option(d,date(d,true),state.day)).join('')+option(allDays,t('כל הימים','All days'),state.day)+'</select></label>';
  const go=(n,caption)=>btn('step',n,icon((n===1)===en?'right':'left',16),'step',label(caption)+(at>=0&&!dates[at+n]?' disabled':''));
  $('#issue').innerHTML='<div class="dateline"><div class="edition"><span>'+t('סקירה יומית','Daily brief')+'</span><i></i><bdi>'+esc(data.zone)+'</bdi></div>'+
    '<h1>'+daySelect+'</h1><div class="date-controls">'+go(-1,t('יום קודם','Previous day'))+go(1,t('יום הבא','Next day'))+
    '<span id="day-count" role="status"></span></div><small class="coverage">'+
    t('בכל הקובץ','Full snapshot')+' · '+cov.sessions+' '+t('הקלטות','recordings')+
    (cov.ms?' · '+t('משך הקטעים כ־','Approx. excerpt duration ')+bdi(duration):'')+
    '</small></div><div id="time"></div>';
}
function timeChart(cards){
  const counts=Array(24).fill(0);
  for(const c of cards){
    const set=new Set();
    for(const s of c.proof)if(state.day===allDays||s.day===state.day)set.add(s.hour);
    for(const h of set)counts[h]++;
  }
  const peak=Math.max(...counts,1),hour=state.hour;
  const mode=hour<0?t('כל השעות','All hours'):pad(hour)+':00 – '+pad(hour)+':59';
  let bars='';
  const stop=counts[hour]?hour:counts.findIndex(n=>n>0);
  for(let h=0;h<24;h++){
    const n=counts[h],height=n?Math.max(9,Math.round(62*n/peak)):3;
    const key=pad(h)+':00 · '+n+' '+t('הערות','notes');
    const ticks=h%3===0?pad(h):'';
    bars+=btn('hour',h,'<svg viewBox="0 0 22 66" preserveAspectRatio="none" aria-hidden="true"><rect x="2" width="18" y="'+(64-height)+'" height="'+height+'" rx="2"/></svg>'+
      '<span>'+ticks+'</span><em>'+key+'</em>','bar',pressed(hour===h)+label(key)+
        ' tabindex="'+(h===stop?0:-1)+'" aria-keyshortcuts="ArrowLeft ArrowRight Home End"'+(n?'':' disabled'));
  }
  $('#time').innerHTML='<div class="time-top"><span>'+icon('sun',17)+t('הערות לפי שעת מקור','Notes by source hour')+'</span>'+
    btn('hour',-1,bdi(mode)+(hour<0?'':icon('close',14)),'clearhour',hour<0?' disabled':'')+'</div>'+
    '<div id="bars" dir="ltr" role="group"'+label(t('בחירת שעה','Select hour'))+'>'+bars+'</div>';
}
function filters(){
  const control=(id,title,choices)=>'<label class="pick"><select id="'+id+'"'+label(title)+'>'+choices+'</select>'+icon('down',15)+'</label>';
  const kindsUsed=new Set(cards.map(c=>c.kind));
  $('#filters').innerHTML='<label class="find">'+icon('search',19)+'<input id="search" type="search" autocomplete="off" spellcheck="false" maxlength="200" dir="auto" value="'+esc(state.q)+'" placeholder="'+
    t('חיפוש בהערות ובמקורות','Find notes or sources')+'"'+label(t('חיפוש בהערות ובמקורות','Search notes and excerpts'))+'></label>'+
    control('project',t('פרויקט','Project'),option('',t('כל הפרויקטים','All projects'),state.project)+
      projects.map((p,i)=>option(String(i),p,state.project)).join('')+(cards.some(c=>!c.project)?option('-',t('ללא פרויקט','No project'),state.project):''))+
    control('kind',t('סוג הצעה','Proposal type'),option('',t('כל הסוגים','All types'),state.kind)+
      Object.keys(kinds).filter(k=>kindsUsed.has(k)).map(k=>option(k,name(k),state.kind)).join(''))+
    control('order',t('סדר התצוגה','Sort'),option('time',t('לפי השעה','By time'),state.order)+option('priority',t('עדיפות מוצעת','Suggested priority'),state.order))+
    btn('reset','',t('איפוס','Reset'),'reset');
}
function outline(scope){
  const active=tree[state.topic],path=[];
  for(let p=active;p;p=p.parent)path.unshift(p);
  const title=active?active.name:state.topic===-2?t('ללא נושא','Unassigned'):t('כל הנושאים','All topics');
  const kids=active?active.children:roots;
  const rows=kids.map(node=>({node,n:scope.filter(c=>node.all.has(c)).length})).sort((a,b)=>b.n-a.n||a.node.name.localeCompare(b.node.name));
  const number=scope.filter(c=>!c.leaves.length).length;
  const headline=t('מפתח נושאים','Topic index');
  $('#outline').className=outlineOpen?'unfold':'';
  $('#outline').innerHTML='<div class="aside-title">'+icon('branch')+headline+'</div>'+
    btn('outline','',icon('branch')+'<span>'+bdi(title)+'</span>'+icon('down'),'outline-toggle',' aria-expanded="'+outlineOpen+'"')+
    '<div class="outline-body"><div class="crumbs">'+btn('topic',-1,'<span>'+t('כל הנושאים','All topics')+'</span><bdi>'+scope.length+'</bdi>','root',pressed(state.topic===-1))+
    path.map(p=>btn('topic',p.id,icon(en?'right':'left',14)+bdi(p.name),'crumb',pressed(p===active))).join('')+'</div>'+
    '<div class="branch-list">'+rows.map(({node,n})=>btn('topic',node.id,'<span>'+bdi(node.name)+'</span><bdi>'+n+'</bdi>'+(node.children.length?icon(en?'right':'left',14):'<i></i>'),'branch',n?'':' disabled')).join('')+
    (!active&&number?btn('topic',-2,'<span>'+t('ללא נושא','Unassigned')+'</span><bdi>'+number+'</bdi><i></i>','branch',pressed(state.topic===-2)):'')+
    (!rows.length&&active?btn('topic',active.parent?.id??-1,icon('back',16)+t('לרמה הקודמת','Up one level'),'up'):'')+'</div>'+
    '<p class="key">'+t('השיוך לנושאים משוער. הערה יכולה להופיע ביותר מענף אחד.','Topic assignments are estimates. A note can appear in several branches.')+'</p></div>';
}
function sourceBlock(s){
  const status=s.verified?t('נוסח שנבדק','Reviewed transcript'):t('תמלול משוער','Unverified transcript');
  const start=precise(s.start);
  const end=s.end&&s.end>s.start?' – '+(dayKey(s.end)!==s.day?date(dayKey(s.end))+' · ':'')+precise(s.end):'';
  const voice=(!s.speaker||s.speaker==='unknown')?t('קול לא מזוהה','Unidentified voice'):t('שיוך משוער','Estimated voice')+' '+bdi(s.speaker);
  return '<figure><figcaption><strong>'+status+'</strong>'+atlasLink('#e-'+s.anchor,s.anchor,'cite')+'</figcaption>'+
    '<blockquote dir="auto">'+esc(s.text)+'</blockquote>'+
    (!s.text?'<i>'+t('אין טקסט בקטע','No transcript in this excerpt')+'</i>':'')+
    '<div class="byline">'+voice+(s.overlap?' · '+t('חפיפה','Overlap'):'')+' · '+t('הקלטה','Recording')+' '+s.session+'</div>'+
    '<small>'+date(s.day)+' · <bdi dir="ltr">'+start+end+'</bdi></small>'+
    (s.originalText!=null&&s.originalText!==s.text?'<details><summary>'+t('תמלול ראשוני לפני עריכה','Initial transcript before edits')+'</summary><blockquote dir="auto">'+esc(s.originalText)+'</blockquote></details>':'')+'</figure>';
}
function evidence(c){
  const n=c.number,open=expanded.has(n),start=expanded.get(n)||0,stopAt=Math.min(c.proof.length,start+6);
  const action=btn('proof',n,icon('volume',17)+t('מקורות','Sources')+' <bdi>'+c.proof.length+'</bdi>'+icon('down',14),'proof-toggle',
    label(t('מקורות להערה','Sources for note')+' '+n+' · '+c.proof.length+' '+t('קטעי תמליל','transcript excerpts'))+' aria-expanded="'+open+'"');
  let section='';
  if(open){
    const scope=sourceScope(c),chosen=new Set(scope),ordered=scope.concat(c.proof.filter(s=>!chosen.has(s)));
    section='<div class="proof">'+(scope.length<c.proof.length?'<small>'+t('מקורות בטווח הנבחר מופיעים ראשונים.','Sources inside the selected window appear first.')+'</small>':'')+
      ordered.slice(start,stopAt).map(sourceBlock).join('')+
      (c.proof.length>6?pager('sourcePage',n,start,stopAt,c.proof.length,6):'')+'</div>';
  }
  return {action,section};
}
function references(c){
  const n=c.number,open=linked.has(n),similar=related(c);
  if(!c.prior.length&&!c.next.length&&!similar.length)return {action:'',section:''};
  function link(number,topic=''){
    const ref=notes.get(number);
    return btn('jump',number,'<bdi>№ '+pad(number)+'</bdi><span>'+bdi(ref.title)+(topic?'<small>'+bdi(topic)+'</small>':'')+'</span>'+icon(en?'right':'left',15),'reference',' data-from="'+n+'"');
  }
  const group=(title,body)=>body?'<section><h4>'+title+'</h4>'+body+'</section>':'';
  return {action:btn('refs',n,icon('link',16)+t('קשרים','Connections')+icon('down',14),'refs-toggle',' aria-expanded="'+open+'"'),
    section:open?'<div class="links">'+group(t('נשען על','Builds on'),c.prior.map(k=>link(k)).join(''))+
    group(t('המשך בהערות','Continued in'),c.next.map(k=>link(k)).join(''))+
    group(t('באותו נושא בלבד','Shared topic only'),similar.map(([id,topic])=>link(id,topic)).join(''))+'</div>':''};
}
function pager(act,n,start,end,total,size){
  const move=(dir,caption)=>btn(act,n,icon((dir===1)===en?'right':'left'),'',label(caption)+' data-offset="'+(start+dir*size)+'"'+
    ((dir>0?end>=total:start===0)?' disabled':''));
  return '<div class="pager">'+move(-1,t('הקודם','Previous'))+'<bdi>'+(start+1)+'–'+end+' / '+total+'</bdi>'+move(1,t('הבא','Next'))+'</div>';
}
function article(c){
  const n=c.number,refs=references(c),e=evidence(c);
  const exact=c.body&&c.proof.find(s=>s.text.includes(c.body));
  const format=c.end-c.start<60000?precise:clock;
  const time=(c.days.size>1||c.ends!==c.proof[0].day||state.day===allDays?date(c.proof[0].day)+' · ':'')+
    '<bdi dir="ltr">'+format(c.start)+(c.end>c.start?' – '+(c.ends!==c.proof[0].day?date(c.ends)+' · ':'')+format(c.end):'')+'</bdi>';
  const topicButtons=c.leaves.map((node,i)=>btn('topic',node.id,c.topics[i].map(bdi).join(icon(en?'right':'left',12)),'path')).join('');
  return '<article id="b-'+n+'" class="note '+(selected===n?'target':'')+'" tabindex="-1" aria-labelledby="title-'+n+'" aria-describedby="origin-'+n+'">'+
    (selected===n&&trail.length?btn('return','',icon('back',16)+t('חזרה להערה ','Back to note ')+bdi('№ '+pad(trail.at(-1).from)),'back'):'')+
    '<div class="kicker"><bdi>№ '+pad(n)+'</bdi><span class="type type-'+c.kind+'">'+name(c.kind)+'</span>'+
    (c.project?btn('project',projects.indexOf(c.project),bdi(c.project),'project'):'')+'<time>'+time+'</time></div>'+
    '<h3 dir="auto" id="title-'+n+'">'+esc(c.title)+'</h3>'+
    '<div class="origin" id="origin-'+n+'">'+(exact?
      t('קטע תמלול שנבחר בידי AI · הכותרת משוערת','Transcript selected by AI · provisional title'):
      t('פרשנות AI לבדיקה','AI interpretation · unverified'))+
      (state.order==='priority'?' · '+t('עדיפות מוצעת','Suggested priority')+' '+Math.round(c.priority*100)+'/100':'')+'</div>'+
    (exact?'<figure><figcaption><strong>'+(exact.verified?t('תמלול שנבדק','Reviewed transcript'):
      t('העתק מדויק מהתמלול המשוער','Exact text from unverified transcript'))+'</strong>'+
      atlasLink('#e-'+exact.anchor,exact.anchor,'cite')+'</figcaption><blockquote dir="auto">'+esc(c.body)+'</blockquote></figure>':
      c.body?'<p class="body" dir="auto">'+esc(c.body)+'</p>':'')+
    (topicButtons?'<div class="paths">'+topicButtons+'</div>':'')+
    '<div class="tools">'+e.action+refs.action+'</div>'+e.section+refs.section+'</article>';
}
function noteIndex(){
  const q=fold(state.q.trim());
  const initial=cards.filter(c=>(state.day===allDays||c.days.has(state.day))&&(!state.kind||c.kind===state.kind)&&
    (!state.project||(state.project==='-'?!c.project:c.project===projects[state.project]))&&searchMatch(c,q));
  const topic=c=>state.topic===-1||(state.topic===-2?!c.leaves.length:tree[state.topic].all.has(c));
  timeChart(initial.filter(topic));
  const scope=state.hour<0?initial:initial.filter(c=>hours.get(state.hour)?.has(c)&&sourceScope(c).length);
  outline(scope);
  visible=scope.filter(topic);
  for(const c of visible)c.at=sourceScope(c)[0].start;
  visible.sort((a,b)=>(state.order==='priority'?b.priority-a.priority:0)||a.at-b.at||a.number-b.number);
  $('#day-count').innerHTML='<bdi>'+visible.length+'</bdi> '+t('הערות','notes')+' · <bdi>'+new Set(visible.flatMap(c=>sourceScope(c).map(s=>s.anchor))).size+'</bdi> '+t('קטעי מקור','excerpts');
}
function articles(){
  const start=state.page*perPage,end=Math.min(visible.length,start+perPage);
  const last=trail.at(-1);
  $('#heading').innerHTML='<div class="heading-line"><h2 tabindex="-1">'+t('מתוך השיחות','From the conversations')+'</h2>'+
    (last?btn('return','',icon('back',16)+t('חזרה להערה ','Back to note ')+bdi('№ '+pad(last.from)),'back'):'')+'</div>'+
    '<small>'+t('כל ההערות הן הצעות AI שטרם אומתו. הזמנים משוערים.','All notes are AI proposals awaiting review. Times are estimates.')+'</small>';
  $('#articles').innerHTML=visible.length?visible.slice(start,end).map(article).join('')+
    (visible.length>perPage?pager('page','',start,end,visible.length,perPage):''):
    '<div class="empty">'+icon('search',28)+'<h3>'+t('אין הערות מתאימות','No matching notes')+'</h3>'+
      btn('reset','',t('ניקוי מסננים','Clear filters'),'back')+'</div>';
}
function render(){
  clearTimeout(queryTimer);
  mast();issue();filters();noteIndex();articles();
}
function reveal(n){
  const el=$('#b-'+n);if(!el)return;
  el.focus({preventScroll:true});
  el.scrollIntoView({block:'start'});
}
function jump(n,from){
  const target=notes.get(n);
  if(!target)return;
  if(from!==undefined){
    trail.push({from,state:{...state},expanded:new Map(expanded),linked:new Set(linked)});
    if(trail.length>32)trail.shift();
  }
  if(!visible.includes(target))state={...defaults,day:target.proof[0].day,order:state.order};
  selected=n;expanded=new Map();linked=new Set([n]);outlineOpen=false;
  noteIndex();
  state.page=Math.max(0,Math.floor(visible.indexOf(target)/perPage));
  render();reveal(n);
}
function refreshOne(n,selector){
  const el=$('#b-'+n);el.outerHTML=article(notes.get(n));
  const target=$('#b-'+n+' '+selector);
  if(target)target.focus({preventScroll:true});
}
function resetPage(){
  state.page=0;expanded.clear();linked.clear();selected=null;
}
function focusNotes(){
  $('#heading h2').focus({preventScroll:true});
  $('#heading').scrollIntoView({block:'start'});
}
document.addEventListener('keydown',event=>{
  if(event.ctrlKey||event.metaKey||event.altKey||!event.target.matches('.bar'))return;
  const cells=[...document.querySelectorAll('.bar:enabled')],current=cells.indexOf(event.target);
  const move={ArrowLeft:current-1,ArrowRight:current+1,Home:0,End:cells.length-1}[event.key];
  if(!Number.isInteger(move))return;
  event.preventDefault();
  if(!cells[move])return;
  for(const cell of cells)cell.tabIndex=cell===cells[move]?0:-1;
  cells[move].focus();
});
document.addEventListener('click',event=>{
  const control=event.target.closest('button[data-act]');if(!control||control.disabled)return;
  const {act,v,from,offset}=control.dataset,n=Number(v);
  switch(act){
    case 'skip':focusNotes();return;
    case 'language':en=!en;render();$('.lang').focus({preventScroll:true});return;
    case 'step':{
      const current=dates.indexOf(state.day);
      state.day=current===-1?(n>0?dates[0]:dates.at(-1)):dates[current+n];
      state.hour=-1;break;
    }
    case 'hour':state.hour=state.hour===n?-1:n;break;
    case 'outline':outlineOpen=!outlineOpen;noteIndex();$('.outline-toggle').focus({preventScroll:true});return;
    case 'topic':state.topic=n;outlineOpen=false;break;
    case 'project':state.project=v;break;
    case 'reset':state={...defaults,day:state.day};outlineOpen=false;trail.length=0;break;
    case 'jump':jump(n,Number(from));return;
    case 'return':{
      const last=trail.pop();if(!last)return;
      state=last.state;selected=last.from;expanded=last.expanded;linked=last.linked;
      render();reveal(selected);return;
    }
    case 'proof':
      if(expanded.has(n))expanded.delete(n);else expanded.set(n,0);
      refreshOne(n,'.proof-toggle');return;
    case 'refs':
      if(linked.has(n))linked.delete(n);else linked.add(n);
      refreshOne(n,'.refs-toggle');return;
    case 'sourcePage':
      expanded.set(n,Number(offset));refreshOne(n,'.proof .cite');$('#b-'+n+' .proof').scrollIntoView({block:'start'});return;
    case 'page':
      state.page=Math.floor(Number(offset)/perPage);articles();focusNotes();return;
    default:return;
  }
  resetPage();render();
  if(act==='hour'){
    const target=$('.bar[data-v="'+n+'"]:enabled')||$('.bar[tabindex="0"]');
    for(const cell of document.querySelectorAll('.bar'))cell.tabIndex=cell===target?0:-1;
    target?.focus({preventScroll:true});
  }
  if(act==='step')($('.step[data-v="'+n+'"]:enabled')||$('#day')).focus({preventScroll:true});
  if(act==='topic'){
    const toggle=$('.outline-toggle');
    (toggle.getClientRects().length?toggle:$('.crumbs [aria-pressed="true"]')||$('.root')).focus({preventScroll:true});
  }
  if(act==='project'||act==='reset')$(act==='project'?'#project':'.reset').focus({preventScroll:true});
  if(act==='topic'||act==='project'||act==='reset')$('#filters').scrollIntoView({block:'start'});
});
document.addEventListener('change',event=>{
  const {id,value}=event.target;
  if(!['project','kind','day','order'].includes(id))return;
  state[id]=value;
  if(id==='day')state.hour=-1;
  resetPage();render();
  $('#'+id).focus({preventScroll:true});
});
document.addEventListener('input',event=>{
  if(event.target.id!=='search')return;
  state.q=event.target.value;clearTimeout(queryTimer);
  queryTimer=setTimeout(()=>{resetPage();noteIndex();articles()},130);
});
function fragment(){
  const match=/^#b-([0-9]{1,16})$/.exec(location.hash);
  if(match)jump(Number(match[1]));
}
window.addEventListener('hashchange',fragment);
render();fragment();
})();
