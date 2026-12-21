'use strict';
(() => {
const $=selector=>document.querySelector(selector);
const archive=window.AtlasArchive||null;
const native=!archive&&!!window.AtlasNative;
const getPref=(key)=>{if(archive)return null;try{return localStorage.getItem('atlas.'+key)}catch{return null}};
const setPref=(key,value)=>{if(archive)return;try{localStorage.setItem('atlas.'+key,value)}catch{}};
let english=getPref('lang')==='en';
const t=(he,en)=>english?en:he;
const locale=()=>english?'en-GB':'he-IL';
const esc=value=>String(value??'').replace(/[&<>"'\r]/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;','\r':'&#13;'}[char]));
const turns=window.createAtlasTurns(t,esc);
const two=n=>String(n).padStart(2,'0');
const formatters=new Map();
const displayDate=(ms,opts={day:'numeric',month:'long',year:'numeric'})=>{
  const k=locale()+JSON.stringify(opts);
  if(!formatters.has(k))formatters.set(k,new Intl.DateTimeFormat(locale(),opts));
  return formatters.get(k).format(ms);
};
const clock=ms=>{const d=new Date(ms);return two(d.getHours())+':'+two(d.getMinutes())};
const duration=ms=>{const s=Math.floor((ms||0)/1000);return [Math.floor(s/3600),Math.floor(s/60)%60,s%60].map(two).join(':')};
const size=b=>b>1e9?(b/1e9).toFixed(1)+' GB':b>1e6?(b/1e6).toFixed(1)+' MB':Math.round(b/1e3)+' KB';
const scales=['minute','hour','day','week','month','year'];
const scaleNames=()=>[t('דקה','Min'),t('שעה','Hour'),t('יום','Day'),t('שבוע','Week'),t('חודש','Month'),t('שנה','Year')];
const kinds=()=>({action:t('משימה','Action'),idea:t('רעיון','Idea'),vision:t('חזון','Vision'),decision:t('החלטה','Decision'),question:t('שאלה','Question'),note:t('הערה','Note')});
const paths={
  voices:'M2 10v4m4-8v12m4-15v18m4-14v10m4-8v6m4-5v4',
  atlas:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 1v3m0 16v3M1 12h3m16 0h3M15 6l-1.2 7.8L9 18l1.2-7.8L15 6Z',
  map:'M5 7a2.5 2.5 0 1 0 0 .1ZM16 5a2.5 2.5 0 1 0 0 .1ZM12 19a2.5 2.5 0 1 0 0 .1ZM23 14a2.5 2.5 0 1 0 0 .1ZM5 7l6-2m4.5 2 4 5m-1 3L12 18M4 9l4 8m5-10-3 9',
  transcript:'M4 4h16v14H9l-5 4ZM8 9h8m-8 4h5',
  library:'M4 4v16m5-16v16m5-15 5 15M3 6h2M8 16h2m4-8 2-.7',
  prefs:'M3 6h3m4 0h11M3 12h10m4 0h4M3 18h5m4 0h9M6 4v4h4V4Zm7 6v4h4v-4Zm-5 6v4h4v-4Z',
  mic:'M9 5a3 3 0 0 1 6 0v7a3 3 0 0 1-6 0ZM5 10v2a7 7 0 0 0 14 0v-2M12 19v3M8 22h8',
  pause:'M8 5v14m8-14v14',play:'M7 4v16l13-8Z',stop:'M6 6h12v12H6Z',
  back:'m15 6-6 6 6 6',next:'m9 6 6 6-6 6',close:'M6 6l12 12M6 18 18 6',
  search:'M17 10.5a6.5 6.5 0 1 1-13 0 6.5 6.5 0 1 1 13 0Zm-1.5 4.5L21 21',
  calendar:'M4 5h16v16H4ZM8 3v4m8-4v4M4 10h16M8 14h2m4 0h2m-8 3h2',
  share:'M12 16V3m-5 5 5-5 5 5M4 13v7h16v-7',download:'M12 3v13m-5-5 5 5 5-5M4 15v6h16v-6',
  trash:'M4 6h16m-11 0V3h6v3m-9 0 1 15h10l1-15M10 10v7m4-7v7',
  time:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 7v5l4 2',
  list:'M4 5h16M4 12h16M4 19h16',check:'m4 12 5 5L20 6',
  waveform:'M3 10v4m4-8v12m5-16v20m5-16v12m4-8v4',plus:'M12 4v16M4 12h16',
  minus:'M4 12h16',reset:'M3 4v6h6M4 9a8.5 8.5 0 1 1 1 9',focus:'M3 9V4h5m8 0h5v5M3 15v5h5m8 0h5v-5M8 12h8m-4-4v8',
  shield:'M12 2 3 6v5c0 5 4 9 9 11 5-2 9-6 9-11V6ZM8 12l3 3 5-6',
  layers:'m2 8 10-5 10 5-10 5Zm1 5 9 4 9-4M3 17l9 4 9-4'
};
const icon=name=>'<svg class="ico" viewBox="0 0 24 24" aria-hidden="true"><path d="'+paths[name]+'"/></svg>';
const button=(action,inner,cls='',attrs='')=>'<button type="button" class="'+cls+'" data-act="'+action+'" '+attrs+'>'+inner+'</button>';
const tool=(action,glyph,name,cls='',attrs='')=>button(action,icon(glyph),'icon '+cls,'aria-label="'+esc(name)+'" title="'+esc(name)+'" '+attrs);
const active=(v)=>v?' active':'';
const flag=(v)=>'aria-pressed="'+!!v+'"';
let sample=archive||createAtlasDemo(english),source=archive?'file':native?'device':'demo',imported=[];
let whole=false,indexPage=0,displayStart=0,displayEnd=0,playingUrl=null,clipRequest=null,returnWord=null;
let page='map',focus=native?Date.now():sample.pivot,scale=2,cumulative=false,topic=[],treeView=false;
let related=[];
let treePage=0,treeKey='';
const topicStats=new WeakMap();
let pickedKind='',project='',query='',speaker='',relevance=0,onlySession='',showAll=false;
let state={status:'idle',retentionDays:0},sessions=[],engine={state:'absent'},items=[],allItems=[],more=false;
let catalogRevision=null;
let lastError='',bridgeError='',timer,dialogMode='',selectedSession='',nextFrame=null;
let awaitingStart=false,offset=0,windowKey='',deferredData=false;
const pageSize=100;
let liveFollow=false,seenFrame=0;
let recap=null,recapTimer=null;
let liveCaption=null;
let newestFirst=false,scrub=null;
let decision='',tally=null,matchedCount=0,assignments=null,assignmentOffset=0,assignmentMore=false;
let replay=null,replayTimer=null,returnPoint=null,previewEnd=null,pinnedExcerpt=null;
const activePageSize=()=>replay&&source==='device'?12:pageSize;
const demoChanges=new Map();
const audits=new Map();
let reviewRow=null,collectTurns=null,reviewMedia=null;
const modal=$('#modal');
const finder=native&&window.createArchiveSearch?window.createArchiveSearch({
  modal,call,t,esc,icon,popup,displayDate,clock,withMs:value=>withMs(value),
  session:id=>sessions.find(s=>s.id===id),
  jump:row=>{discardReplay();returnPoint=null;source='device';jumpToSource(row)}
}):null;
const names=native&&window.createSessionNames?window.createSessionNames({
  call,modal,t,esc,icon,displayDate,clock,popup,close,toast,refresh
}):null;
const restore=native&&window.createTimelineRestore?window.createTimelineRestore({
  call,modal,t,esc,icon,button,displayDate,clock,duration,size,popup,close,toast,refresh,
  busy:()=>recording()||awaitingStart
}):null;
function toast(message){
  if(modal.open){
    let banner=modal.querySelector('.modal-status');
    if(!banner){banner=document.createElement('p');banner.className='modal-status';banner.setAttribute('role','status');modal.append(banner)}
    banner.textContent=message;
    banner.scrollIntoView({block:'nearest'});
    return;
  }
  clearTimeout(timer);$('#toast').textContent=message;$('#toast').classList.add('open');
  timer=setTimeout(()=>$('#toast').classList.remove('open'),4100);
}
function call(action,params={},silent=false){
  let result;
  try { result=JSON.parse(window.AtlasNative.call(JSON.stringify({action,...params}))) }
  catch { result={ok:false,error:t('אין חיבור למכשיר','Device unavailable')} }
  if(!result?.ok&&!silent) toast(result?.error||t('הפעולה נכשלה','Request failed'));
  return result??{ok:false};
}
function shift(instant,unit,steps){
  const d=new Date(instant);
  if(unit<2)return instant+steps*(unit?3600000:60000);
  if(unit===2||unit===3)d.setDate(d.getDate()+steps*(unit===3?7:1));
  else {
    const day=d.getDate();d.setDate(1);
    d.setMonth(d.getMonth()+steps*(unit===4?1:12));
    d.setDate(Math.min(day,new Date(d.getFullYear(),d.getMonth()+1,0).getDate()));
  }
  return +d;
}
function frame(ms=focus,unit=scale){
  const d=new Date(ms);
  if(unit<2){
    // Preserve the actual UTC offset of the selected instant during a repeated local hour.
    const length=unit?3600000:60000,zone=d.getTimezoneOffset()*60000;
    const start=Math.floor((ms-zone)/length)*length+zone;
    return [start,start+length];
  }
  if(unit===3)d.setDate(d.getDate()-(d.getDay()+6)%7);
  if(unit===5)d.setMonth(0);
  if(unit>=4)d.setDate(1);
  d.setHours(0,0,0,0);
  return [+d,shift(+d,unit,1)];
}
function frameName(){
  if(whole)return t('כל התקופות','All time');
  if(scale===5)return String(new Date(focus).getFullYear());
  if(scale===4)return displayDate(focus,{month:'long',year:'numeric'});
  if(scale===3){
    const [a,b]=frame(),showYear=new Date(a).getFullYear()!==new Date(b-1).getFullYear();
    return displayDate(a,{day:'numeric',month:'short',year:showYear?'numeric':undefined})+' – '+
      displayDate(b-1,{day:'numeric',month:'short',year:'numeric'});
  }
  return displayDate(focus)+(scale<2?' · '+clock(frame()[0]):'');
}
const validItem=item=>item&&typeof item.text==='string'&&Number.isFinite(item.startedAt)&&
   item.startedAt>0&&item.startedAt<4.1e12&&typeof item.id==='string'&&typeof item.sessionId==='string'&&
   ['speaker','summary','language','project','kind','model','classification','originalText','decision','originalSpeaker','attribution'].every(k=>item[k]==null||typeof item[k]==='string')&&
   (item.revision==null||Number.isSafeInteger(item.revision))&&
   ['offsetMs','endAt','confidence','relevance'].every(k=>item[k]==null||Number.isFinite(item[k]))&&
   ['verified','overlap','reviewFallback','acousticReview'].every(k=>item[k]==null||typeof item[k]==='boolean')&&
   Array.isArray(item.topics)&&item.topics.every(path=>Array.isArray(path)&&path.every(label=>typeof label==='string'));
const voiceKey=i=>source==='demo'?i.speaker:JSON.stringify([i.sessionId,i.speaker||'unknown']);
function voiceName(i){
  if(turns.valid(i))return t('מספר קולות','Multiple voices');
  return !i.speaker||i.speaker==='unknown'?t('קול לא מזוהה','Unknown voice'):i.speaker;
}
function voiceOption(i){
  const name=i.speaker==='unknown'?t('קול לא מזוהה או מספר קולות','Unknown or mixed voices'):voiceName(i);
  if(source==='demo')return name;
  const start=sessions.find(s=>s.id===i.sessionId)?.startedAt;
  return name+' · '+(start?displayDate(start)+' '+clock(start):i.sessionId.slice(-12));
}
function demoHistory(row){
  const first=sample.items.find(i=>i.id===row.id);
  if(!first)return [];
  const history=[{...first,revision:0}];
  for(const update of demoChanges.get(first.id)||[]){
    history.push({...history.at(-1),...update,revision:history.length,originalText:first.text});
  }
  return history;
}
function historyFor(row){
  if(source==='demo')return demoHistory(row);
  if(source!=='device')return [];
  const result=call('history',{sessionId:row.sessionId,id:row.id});
  if(!result.ok)return [];
  return Array.isArray(result.items)?result.items.filter(i=>validItem(i)&&i.id===row.id&&i.sessionId===row.sessionId):[];
}
const matches=(path,branch)=>branch.every((part,i)=>path[i]===part);
const staleRow=row=>row.classification?.endsWith(':prior-text')||
  (row.originalText!=null&&row.originalText!==row.text&&!row.classification);
const vote=row=>row.decision==='accepted'||row.decision==='rejected'?row.decision:'pending';
// Keep tallies on the selected day and branch. As in Ledger.query, proposal
// status and kind are drill-downs applied after counting that scope.
const inScope=row=>(!speaker||voiceKey(row)===speaker)&&(!project||row.project===project)&&
  (!onlySession||row.sessionId===onlySession)&&(!relevance||(row.relevance??-1)>=relevance)&&
  (!topic.length||row.topics.some(p=>matches(p,topic)))&&(!related.length||row.topics.some(p=>matches(p,related)));
function countReviews(rows){
  const totals={all:0,pending:0,accepted:0,rejected:0,actions:0,decisions:0,stale:0};
  for(const row of rows){
    totals.all++;totals[vote(row)]++;
    if(staleRow(row)){totals.stale++;continue}
    if(vote(row)==='rejected')continue;
    if(row.kind==='action')totals.actions++;
    if(row.kind==='decision')totals.decisions++;
  }
  return totals;
}
function queryParams(from,to){
  const params={from,to};
  for(const [key,value] of Object.entries({q:query,sessionId:onlySession,kind:pickedKind,project,decision}))
    if(value)params[key]=value;
  if(topic.length)params.topic=topic;
  if(related.length)params.related=related;
  if(relevance)params.minRelevance=relevance;
  if(source==='device'&&speaker){
    // A label has meaning only inside its recording, including after local review.
    const [session,label]=JSON.parse(speaker);
    params.sessionId=session;params.speaker=label;
  }
  return params;
}
function nativeWindow(from,to){
  const params=queryParams(cumulative?0:from,to);
  const indexed=replay?.history&&replay.key===contextKey();
  const r=call('query',{...params,tally:!indexed,limit:activePageSize(),offset},true);
  if(!r.ok){bridgeError=r.error||t('תמלול לא זמין','Transcript unavailable');return []}
  const found=Array.isArray(r.items)?r.items.filter(validItem):[];
  tally=r.tally||null;more=!!r.more;
  if(indexed)matchedCount=replay.history.stopAt(to-1);
  else if(Number.isSafeInteger(r.matchedCount))matchedCount=r.matchedCount;
  if(page==='map'&&(!indexed||treeView)&&(offset||more)){
    const roll=call('rollup',{...params,limit:100,offset:assignmentOffset},true);
    if(roll.ok&&Array.isArray(roll.items)){
      const links=roll.items.filter(i=>Array.isArray(i.topics)&&matches(i.topics,topic)&&i.count>0);
      assignments=links.map(i=>({topics:[i.topics],weight:i.count}));
      assignmentMore=!!roll.more;
      if(Number.isSafeInteger(roll.matchedCount))matchedCount=roll.matchedCount;
    }
  }
  return found;
}
function loadItems(){
  const [from,end]=frame(),to=replay?replay.at+1:end;
  const key=contextKey();
  if(key!==windowKey){offset=0;assignmentOffset=0;windowKey=key}
  assignments=null;tally=null;matchedCount=-1;assignmentMore=false;
  let found=[];more=false;bridgeError='';
  if(replay?.base){
    let start=0,stop=replay.base.length;
    while(start<stop){
      const mid=(start+stop)>>>1;
      if(replay.base[mid].startedAt<to)start=mid+1;else stop=mid;
    }
    found=replay.base.slice(0,start);
  }else if(archive){
    found=archive.range(whole||cumulative?0:from,whole?Infinity:to,query);
  }else if(source==='device'){
    found=nativeWindow(from,to);
  }else{
    found=(source==='demo'?sample.items.map(row=>demoChanges.has(row.id)?demoHistory(row).at(-1):row):imported).filter(i=>
      (cumulative||i.startedAt>=from)&&i.startedAt<to&&(!query||
      [i.text,i.summary,i.speaker,i.project,...i.topics.flat()].join(' ').toLocaleLowerCase().includes(query.toLocaleLowerCase())));
  }
  allItems=archive||replay?.base?found:found.sort((a,b)=>a.startedAt-b.startedAt);
  const scoped=replay?.base||!(speaker||project||onlySession||relevance||topic.length||related.length)?allItems:allItems.filter(inScope);
  if(!tally&&!replay)tally=countReviews(scoped);
  items=replay?.base||!(decision||pickedKind)?scoped:scoped.filter(i=>
    (!decision||vote(i)===decision)&&(!pickedKind||i.kind===pickedKind));
  if(matchedCount<0)matchedCount=items.length;
  if(replay&&source==='device'&&!offset)replay.preview=items.at(-1);
  if(replay?.citation)resolveCitation();
  displayEnd=source==='file'?Math.max(0,items.length-offset):items.length;
  displayStart=source==='file'?Math.max(0,displayEnd-pageSize):0;
  if(source==='file')more=!!displayStart;
}
function clearFilters(){
  topic=[];related=[];pickedKind='';project='';speaker='';query='';relevance=0;showAll=false;onlySession='';offset=0;decision='';
}
function contextKey(){
  return JSON.stringify([frame(),source,whole,cumulative,topic,related,pickedKind,project,speaker,relevance,query,onlySession,decision,english]);
}
// Simultaneous speech shares an instant. Keep the selected branch's exact
// excerpt across paging and zoom without retaining a second transcript page.
const citationScope=()=>JSON.stringify([source,topic,related,pickedKind,project,query,speaker,relevance,onlySession,decision]);
const citationGone=()=>t('קטע המקור שנבחר אינו זמין כעת.','The selected source is unavailable.');
function citationKey(){
  if(!replay?.citation)return null;
  const {at,path,scope,id,sessionId}=replay.citation;
  return {at,path,scope,id,sessionId};
}
function restoreCitation(saved){
  if(!saved||saved.scope!==citationScope())return;
  if(!replay||replay.at!==saved.at){toast(citationGone());return}
  replay.citation=saved;
}
function resolveCitation(){
  const pin=replay.citation;
  if(replay.at!==pin.at){replay.citation=null;return}
  if(source==='device'&&offset)return;
  const matchesPin=row=>row.startedAt===pin.at&&row.topics.some(path=>matches(path,pin.path))&&
    (pin.id==null||row.id===pin.id&&row.sessionId===pin.sessionId);
  let chosen=null;
  if(source==='device'){
    chosen=items.find(matchesPin);
    if(!chosen&&!bridgeError){
      // Limit the lookup to this branch, millisecond and all active filters.
      const params={...queryParams(pin.at,pin.at+1),topic:pin.path,limit:1,offset:0};
      if(pin.sessionId)params.sessionId=pin.sessionId;
      const hit=call('query',params,true);
      const candidate=hit.ok&&hit.items?.[0];
      if(validItem(candidate)&&matchesPin(candidate)&&(!params.sessionId||candidate.sessionId===params.sessionId))chosen=candidate;
    }
  }else{
    for(let i=items.length-1;i>=0&&items[i].startedAt===pin.at;i--)
      if(matchesPin(items[i])){chosen=items[i];break}
  }
  pin.row=chosen||null;
  if(chosen){pin.id=chosen.id;pin.sessionId=chosen.sessionId}
}
function previewSource(){
  if(replay?.citation)return replay.citation.row;
  return source==='device'?replay?.preview:items.at(-1);
}
function citesBranch(name){
  if(!replay)return false;
  const row=previewSource();
  return !!row&&(replay.citation?replay.citation.path[topic.length]===name:
    row.topics.some(path=>matches(path,topic)&&path[topic.length]===name));
}
const sourceAt=index=>String(index)==='-1'?replay?.citation?.row:items[index];
function historyForReplay(rows,cursor){
  return new AtlasTopicHistory(rows,topic,children(rows,topic),
    name=>children(rows,[...topic,name]),cursor.from,cursor.first,cursor.last);
}
function indexReplay(cursor,count){
  if(!AtlasReplayIndex.allowed(count)){cursor.indexState='limited';return}
  const params=queryParams(cumulative?0:cursor.from,cursor.to);
  const index=new AtlasReplayIndex(params.from,params.to,count);
  cursor.indexState='loading';
  function next(){
    if(replay!==cursor||cursor.key!==contextKey())return;
    if(document.hidden){cursor.key='';return}
    // Yield between bridge calls. Leave the indexed time cursor and the originals
    // usable throughout. Never render a partial projection as complete.
    try{
      const request={...params,limit:512};
      if(index.after)request.after=index.after;
      if(!index.add(call('replayIndex',request,true))){setTimeout(next,0);return}
      const local=new AtlasReplay({from:cursor.from,to:cursor.to,times:index.rows.map(i=>i.startedAt)});
      if(local.first!==cursor.first||local.last!==cursor.last)throw Error('Replay interval changed');
      cursor.history=historyForReplay(index.rows,cursor);
      cursor.lookup=local.lookup;
      cursor.indexState='ready';
    }catch{
      cursor.indexState='unavailable';
      syncReplay();return;
    }
    if(modal.open||drag){deferredData=true;return}
    paintCursor(true);
  }
  setTimeout(next,0);
}
function makeReplay(at,pace){
  const [from,to]=whole?[archive.rows[0].startedAt,archive.rows.at(-1).startedAt+1]:frame();
  const local=source!=='device';
  const params=queryParams(from,to);
  const lookup=local?null:(time,forward)=>{
    if(forward?time>=to:time<from)return null;
    const r=call('query',{...params,from:forward?Math.max(time,from):from,to:forward?to:Math.min(time+1,to),
      order:forward?'asc':'desc',limit:1,offset:0},true);
    if(!r.ok)return null;
    return r.items?.[0]?.startedAt??null;
  };
  const cursor=new AtlasReplay({from,to,at,lookup,times:local?items.map(i=>i.startedAt):null,
    overview:pace??matchedCount>100});
  if(cursor.first===null||cursor.last===null||cursor.first>cursor.last){
    toast(t('אין קטעים לשחזור בתקופה שנבחרה.','No excerpts to replay in the selected interval.'));return null;
  }
  cursor.key=contextKey();cursor.base=local?items:null;
  cursor.seek(Math.max(cursor.first,Math.min(cursor.at,cursor.last)));
  if(local)cursor.history=historyForReplay(items,cursor);
  else indexReplay(cursor,matchedCount);
  return cursor;
}
function pauseReplay(){
  clearTimeout(replayTimer);replayTimer=null;
  if(replay&&$('#replay'))syncReplay();
}
function discardReplay(){
  if(replay&&source==='device')offset=0;
  pauseReplay();replay=null;cancelAnimationFrame(cursorFrame);
}
function startReplay(){
  liveFollow=false;
  const cursor=makeReplay();
  if(!cursor)return;
  replay=cursor;offset=0;assignmentOffset=0;showAll=false;treeView=false;
  render();window.scrollTo(0,0);$('#replay-range').focus({preventScroll:true});
}
function replayClock(ms){
  return displayDate(ms,{day:'numeric',month:'short',year:'numeric'})+' · '+clock(ms)+':'+two(new Date(ms).getSeconds())+
    (ms%1000?'.'+String(ms%1000).padStart(3,'0'):'');
}
function replayPanel(){
  if(returnPoint)return '<div class="return-point">'+button('returnReplay',icon('back')+t('חזרה לשחזור','Back to replay'),'link')+
    '<bdi>'+replayClock(returnPoint.at)+'</bdi></div>';
  if(!replay)return '';
  return '<section id="replay" aria-label="'+t('שחזור השיחה','Conversation replay')+'">'+
    '<div class="row"><strong>'+icon('time')+t('שחזור לפי זמן הדיבור','Speech-time replay')+'</strong>'+
    button('endReplay',t('לטווח המלא','Full window')+icon('close'),'link')+'</div>'+
    '<div class="replay-seek"><bdi id="replay-at"></bdi><input id="replay-range" type="range" aria-label="'+t('זמן השחזור','Replay time')+
    '" aria-describedby="replay-help" aria-keyshortcuts="ArrowLeft ArrowRight Home End Space + -" dir="ltr" step="1" min="'+replay.first+'" max="'+replay.last+'" value="'+replay.at+'"></div>'+
    '<small id="replay-help" class="key-hint">'+t('חצים למעבר בין קטעים, רווח להפעלה או השהיה, פלוס ומינוס לשינוי הטווח.',
      'Use arrows for excerpts, Space to play or pause, and plus or minus to zoom.')+'</small>'+
    '<div class="row replay-controls"><div dir="ltr">'+tool('previousEvent','back',t('קטע קודם','Previous excerpt'))+
    tool('playReplay','play',t('הפעלת שחזור','Play replay'),'','id="play-replay"')+
    tool('nextEvent','next',t('קטע הבא','Next excerpt'))+'</div>'+
    button('pace',replay.overview?t('סקירה מהירה','Overview'):t('קטע־קטע','By excerpt'),'chip')+
    '<div dir="ltr">'+tool('zoomOut','minus',t('הרחבת טווח','Zoom out'))+tool('zoomIn','plus',t('צמצום טווח','Zoom in'))+'</div></div>'+
    '<small>'+t('הצגה מצטברת של הגרסאות הנוכחיות עד לרגע זה.','Current revisions shown up to this point.')+
    (source==='device'?' <span id="replay-index" role="status"></span>':'')+'</small>'+
    '<div id="citation-missing" role="status" class="notice" hidden></div>'+
    '<div class="replay-pair">'+button('preview','<small id="preview-origin"></small><bdi id="preview-voice"></bdi><span id="preview-text" dir="auto"></span>'+icon('focus'),'preview')+
    button('summaryInspect','<small id="summary-state"></small><span id="summary-text" dir="auto"></span>'+icon('layers'),'preview preview-summary')+
    '</div></section>';
}
function summaryStatus(row){
  if(staleRow(row)||row.summary&&row.originalText!=null&&row.originalText!==row.text)return t('נדרשת בדיקה מחדש','Recheck needed');
  return vote(row)==='accepted'?t('הצעה אושרה','Proposal accepted'):vote(row)==='rejected'?
    t('הצעה נדחתה','Proposal rejected'):t('לבדיקה','Pending');
}
function summaryBlock(row){
  if(!row.summary)return '';
  return '<section class="synthesis inspect-summary"><span>'+icon('layers')+
    t('סיכום נגזר','Derived summary')+' · '+summaryStatus(row)+'</span><p dir="auto">'+esc(row.summary)+'</p></section>';
}
function syncReplay(){
  if(!replay||!$('#replay'))return;
  const r=replay,playing=replayTimer!==null;
  $('#replay-at').textContent=replayClock(r.at);
  $('#replay-range').value=r.at;
  $('#replay-range').setAttribute('aria-valuetext',replayClock(r.at));
  $('#play-replay').innerHTML=icon(playing?'pause':'play');
  $('#play-replay').title=playing?t('השהיה','Pause replay'):t('הפעלת שחזור','Play replay');
  $('#play-replay').setAttribute('aria-label',$('#play-replay').title);
  $('#replay [data-act="previousEvent"]').disabled=r.at<=r.first;
  $('#replay [data-act="nextEvent"]').disabled=r.at>=r.last;
  $('#replay [data-act="zoomIn"]').disabled=!whole&&scale===0;
  $('#replay [data-act="zoomOut"]').disabled=scale===scales.length-1||whole;
  if(source==='device'){
    const status=$('#replay-index');
    if(status.dataset.state!==r.indexState){
      status.dataset.state=r.indexState;
      status.textContent=({
        loading:t('מכינים את ציר הנושאים…','Preparing topic history…'),
        limited:t('הטווח גדול מדי להצגת היסטוריית נושאים. צמצמו את הטווח.','Narrow the time window to see topic history.'),
        unavailable:t('היסטוריית הנושאים אינה זמינה כרגע. הצפייה בקטעים זמינה.','Topic history unavailable. You can still replay excerpts.'),
        ready:t('ציר הנושאים מוכן.','Topic history ready.')
      })[r.indexState]||'';
    }
  }
  const row=previewSource(),missing=!!r.citation&&!row;
  $('#citation-missing').hidden=!missing;
  $('#citation-missing').textContent=missing?citationGone():'';
  $('.replay-pair').hidden=missing;
  $('#preview-origin').dataset.wording=wordingState(row);
  $('#preview-origin').textContent=source==='demo'?t('דוגמה בדיונית','Fictional source'):
    row?.verified?(source==='file'?t('סומן כמאומת בקובץ','Marked verified in file'):t('תמליל מאומת','Verified transcript')):
    row?.revision?t('ערוך · לא מאומת','Edited · unverified'):t('תמליל משוער','ASR draft');
  const preview=$('#replay [data-act="preview"]');
  preview.disabled=!row;
  preview.title=t('פרטי מקור ותמלול','Inspect source transcript');
  preview.setAttribute('aria-label',preview.title+' · '+$('#preview-origin').textContent+(row?' · '+voiceName(row):''));
  preview.setAttribute('aria-describedby','preview-text');
  $('#preview-voice').textContent=row?voiceName(row):'';
  $('#preview-text').textContent=row?.text||t('ללא תמלול','No transcript');
  const derived=row?.summary||row?.topics?.[0]?.join(' / ');
  const summary=$('[data-act="summaryInspect"]');
  summary.hidden=!derived;
  if(derived){
    $('#summary-state').textContent=(row.summary?t('סיכום נגזר','Derived summary'):t('שיוך לנושא','Topic label'))+' · '+summaryStatus(row);
    $('#summary-text').textContent=derived;
    summary.title=source==='file'?t('הצגת המקור','View source'):t('בדיקת הצעה','Review proposal');
    summary.setAttribute('aria-label',summary.title+' · '+$('#summary-state').textContent);
    summary.setAttribute('aria-describedby','summary-text');
  }
}
function stepReplay(forward){
  pauseReplay();
  if(replay?.step(forward))paintCursor();
}
function zoomReplay(change){
  if(!replay)return;
  pauseReplay();
  const next=Math.max(0,Math.min(scales.length-1,whole?scales.length-1:scale+change));
  jump(replay.at,next);
  $('#replay-range')?.focus({preventScroll:true});
}
function paintCursor(keepPage=false){
  if(!replay||!$('#replay'))return;
  if(keepPage!==true){offset=0;assignmentOffset=0}
  const before=new Set([...document.querySelectorAll('.node[data-path]')].map(el=>el.dataset.path));
  loadItems();
  $('.chart').outerHTML=graphPanel();
  const history=$('#topic-history')||(replay.history&&$('.time-machine'));
  if(history){
    const dialFocused=history.contains(document.activeElement);
    const keep=document.activeElement?.closest('.history-track')?.dataset.value;
    history.outerHTML=topicHistory();
    if(keep!=null)document.querySelector('.history-track[data-value="'+keep+'"]')?.focus({preventScroll:true});
    else if(dialFocused)$('#replay-range').focus({preventScroll:true});
  }
  for(const node of document.querySelectorAll('.node[data-path]'))if(!before.has(node.dataset.path))node.classList.add('appearing');
  $('#readings').innerHTML=readings();
  syncReplay();
  revealSelection();
}
function runReplay(){
  if(!replay)return;
  if(replayTimer!==null){pauseReplay();return}
  if(replay.at>=replay.last)replay.seek(replay.first);
  const tick=()=>{
    if(!replay||document.hidden||modal.open){pauseReplay();return}
    if(!replay.step(true,true)){pauseReplay();return}
    paintCursor();
    if(replay.at>=replay.last){pauseReplay();return}
    replayTimer=setTimeout(tick,850);
  };
  replayTimer=setTimeout(tick,850);paintCursor();
}
function rememberReplay(){
  if(!replay)return;
  returnPoint={at:replay.at,pace:replay.overview,citation:citationKey(),focus,scale,whole,cumulative,topic,related,pickedKind,project,query,
    speaker,relevance,onlySession,decision,treeView,showAll,scroll:window.scrollY};
  discardReplay();
}
function restoreReplay(){
  if(!returnPoint)return;
  const saved=returnPoint;returnPoint=null;pinnedExcerpt=null;page='map';
  ({focus,scale,whole,cumulative,topic,related,pickedKind,project,query,speaker,relevance,onlySession,decision,treeView,showAll}=saved);
  offset=0;assignmentOffset=0;
  loadItems();replay=makeReplay(saved.at,saved.pace);restoreCitation(saved.citation);render();window.scrollTo(0,saved.scroll);
  $('#replay-range')?.focus({preventScroll:true});
}
// The transcript is paged in descending native order. A count of strictly
// later timestamps alone is ambiguous when a page cuts through a tie.
function nativeSourceOffset(row){
  const ms=row.startedAt;
  const later=call('query',{...queryParams(ms+1,frame()[1]),tally:true,limit:1,offset:0},true);
  if(!Number.isSafeInteger(later.matchedCount))return 0;
  const position=rank=>Math.floor((later.matchedCount+rank)/pageSize)*pageSize;
  // A single recording has a unique media offset for each excerpt. Search
  // just the tied rows, ignoring unrelated items outside the selected minute.
  let lo=0,hi=matchedCount;
  for(let attempt=0;lo<hi&&attempt<24;attempt++){
    const start=attempt===0?0:Math.floor((lo+hi)/2);
    const tied=call('query',{...queryParams(ms,ms+1),tally:attempt===0,limit:12,offset:start},true);
    const rows=tied.items;
    if(!tied.ok||!Array.isArray(rows)||!rows.length)break;
    const hit=rows.findIndex(i=>i.id===row.id);
    if(hit>=0)return position(start+hit);
    if(attempt===0&&Number.isSafeInteger(tied.matchedCount))hi=tied.matchedCount;
    if(!Number.isFinite(row.offsetMs))break;
    if(rows.at(-1).offsetMs>row.offsetMs)lo=start+rows.length;else hi=start;
  }
  return position(0);
}
function jumpToSource(row){
  if(!row)return;
  rememberReplay();close();clearFilters();
  cumulative=false;whole=false;liveFollow=false;page='transcript';scale=0;focus=row.startedAt;
  showAll=true;onlySession=source==='device'?row.sessionId:'';
  pinnedExcerpt={id:row.id,sessionId:row.sessionId};
  loadItems();
  if(source==='file'){
    const at=items.indexOf(row);
    if(at>=0)offset=Math.floor((items.length-1-at)/pageSize)*pageSize;
  }
  if(source==='device'&&more&&!items.some(i=>i.id===row.id))offset=nativeSourceOffset(row);
  render();window.scrollTo(0,0);
  const el=$('.source-target');
  if(!el)toast(t('הקטע הנבחר לא נמצא בדקה זו.','The selected excerpt could not be located in this minute.'));
  if(el){el.focus({preventScroll:true});el.scrollIntoView({block:'center'})}
}
function changeSource(next){
  finder?.forget();
  discardReplay();returnPoint=null;pinnedExcerpt=null;
  source=next;scale=2;clearFilters();cumulative=false;liveFollow=false;
  focus=source==='demo'?sample.pivot:source==='file'?imported.at(-1)?.startedAt||Date.now():Date.now();page='map';render();
}
const recording=()=>state.status!=='idle';
function recordLabel(){
  return recording()?'<span class="recLamp"></span><bdi id="elapsed">'+duration(state.elapsedMs)+'</bdi>':icon('mic')+'<span>'+t('הקלטה','Record')+'</span>';
}
function chrome(){
  document.documentElement.lang=english?'en':'he';document.documentElement.dir=english?'ltr':'rtl';
  const src=archive?t('לקריאה בלבד','Read only'):source==='demo'?t('הדגמה','Demo'):source==='file'?t('קובץ','File'):t('במכשיר','On device');
  const menu=[['map',t('מפה','Map')],['transcript',t('תמליל','Transcript')],...(archive?
    [...(window.AtlasVoices?[['voices',t('קולות','Voices')]]:[]),['library',t('ימים','Days')],['prefs',t('פרויקטים','Projects')]]:
    [['record',''],['library',t('ארכיון','Library')],['prefs',t('הגדרות','Settings')]])];
  const skip=(target,label)=>'<a href="#'+target+'" class="skip" data-act="skip" data-value="'+target+'">'+label+'</a>';
  const shortcuts=skip('nav',t('דילוג לניווט','Skip to navigation'))+
    (page==='map'?skip(replay?'replay-range':'dial',t('דילוג לבקרי הזמן','Skip to time controls')):'')+
    (['map','transcript','daily'].includes(page)?skip('readings',t('דילוג לקטעי המקור','Skip to source excerpts')):
      page==='voices'?skip('v-current',t('דילוג לתור הבדיקה','Skip to voice queue')):'');
  $('#header').innerHTML=shortcuts+'<div class="wrap">'+button('home',icon('atlas')+'<span dir="ltr">ATLAS</span>','brand','aria-label="Chronicle Atlas"')+
    button('source','<i></i>'+src,'source '+source)+'<span class="spacer"></span>'+
    tool('search','search',t('חיפוש','Search'))+button('language',english?'עב':'EN','language',
      english?'lang="he" aria-label="מעבר לעברית"':'lang="en" aria-label="Switch to English"')+
    (archive?'':button('record',recordLabel(),'toprecord'+active(recording())))+'</div>';
  $('#nav').innerHTML=menu.map(([key,name])=>key==='record'?
    tool('record',recording()?'waveform':'mic',t('הקלטה','Record'),'mobile-mic'+active(recording())):
    button(key,icon(key)+name,'navlink'+active(page===key),page===key?'aria-current="page"':'')).join('');
  $('#nav').setAttribute('aria-label',t('ניווט','Navigation'));
}
function heading(title,extra=''){return '<div class="heading"><h1>'+title+'</h1>'+extra+'</div>'}
function dailyLink(){
  const status=!whole&&!cumulative&&scale===2&&tally?.all?
    (tally.pending+' '+t('לבדיקה','pending')+' · '+tally.accepted+' '+t('אושרו','accepted')):
    displayDate(focus,{month:'short',day:'numeric'});
  return button('daily',icon('check')+'<strong>'+t('סקירה יומית','Daily review')+'</strong><small>'+esc(status)+'</small>'+icon(english?'next':'back'),'daily-link');
}
function dailyPanel(){
  const groups=[['pending',t('לבדיקה','Pending')],['accepted',t('אושרו','Accepted')],['rejected',t('נדחו','Rejected')],['',t('הכול','All')]];
  const scope=filterTags(true);
  const selected=Number(tally[decision||'all']||0);
  return '<section class="daily-panel"><div class="row"><div><h2>'+t('סקירת היום','Review the day')+'</h2><small>'+
    (query?t('בתוצאות החיפוש','Matching search results'):t('סיווגים לפי מצב בדיקה','Proposal review status'))+'</small></div>'+
    button('dayProject',icon('prefs')+esc(short(project||t('כל הפרויקטים','All projects'),16)),'soft')+'</div>'+
    (scope?'<div class="day-scope">'+scope+'</div>':'')+
    '<div class="daily-counts">'+groups.map(([mode,name])=>
      button('vote','<bdi>'+Number(tally[mode||'all']||0)+'</bdi>'+name,'daily-stat '+mode+active(mode===decision),'data-value="'+mode+'" '+flag(mode===decision))).join('')+'</div>'+
    (pickedKind?button('clearKind',esc(kinds()[pickedKind]||pickedKind)+' · <bdi>'+matchedCount+' / '+selected+'</bdi>'+icon('close'),
      'day-kind chip active','aria-label="'+esc(t('הסרת סינון לפי סוג','Remove category filter')+' · '+(kinds()[pickedKind]||pickedKind))+'"'):'')+
    '<div class="day-totals">'+icon('layers')+'<span>'+t('משימות','Actions')+' · '+Number(tally.actions||0)+'</span>'+
      '<span>'+t('החלטות','Decisions')+' · '+Number(tally.decisions||0)+'</span></div>'+
    '<small>'+t('הספירה כוללת הצעות שטרם נבדקו ומדלגת על דחיות וסיווגים ישנים. אישור אינו מבצע משימה.','Counts include pending proposals and exclude rejected or stale ones. Accepting does not execute a task.')+'</small>'+
    (tally.stale?'<p class="notice">'+Number(tally.stale)+' '+t('סיווגים דורשים בדיקה מחדש לאחר שינוי התמליל.','classifications need review after a transcript change.')+'</p>':'')+'</section>';
}
function dayProject(){
  const names=[...new Set(allItems.map(row=>row.project).filter(Boolean))].sort().slice(0,100);
  popup('day-project',t('בחירת פרויקט','Choose a project'),'<form id="day-project-form">'+
    '<label>'+t('שם מדויק או בחירה מהרשימה','Exact name or pick from list')+
    '<input id="day-project" maxlength="100" list="projects" dir="auto" autocomplete="off" value="'+esc(project)+'"></label>'+
    '<datalist id="projects">'+names.map(name=>'<option value="'+esc(name)+'"></option>').join('')+'</datalist>'+
    '<div class="actions"><button class="primary">'+t('החלה','Apply')+'</button>'+button('clearProject',t('כל הפרויקטים','All projects'),'soft')+'</div></form>');
}
function focusSection(target){
  if(!target)return;
  if(!target.matches('a,button,input,select,[tabindex]'))target.tabIndex=-1;
  target.focus({preventScroll:true});
  if(!target.closest('#header,#nav'))target.scrollIntoView({block:'nearest'});
}
// Move only the horizontal strip. Navigating a deep branch must not pull the
// user away from the dial or cause a page jump while replay is running.
function revealSelection(){
  function reveal(item){
    if(!item)return;
    const strip=item.parentElement;
    const area=strip.getBoundingClientRect(),box=item.getBoundingClientRect();
    if(box.left<area.left+5)strip.scrollLeft+=box.left-area.left-5;
    else if(box.right>area.right-5)strip.scrollLeft+=box.right-area.right+5;
  }
  if(topic.length)reveal($('.crumbs button:last-child'));
  if(pickedKind)reveal($('.filter-choices [data-act="kind"].active'));
}
function afterKeyboardRender(previous){
  if(!previous||previous.isConnected||modal.open)return;
  const action=previous.dataset.act;
  let target;
  if(previous.classList.contains('navlink')||action==='home')target=$('#main h1');
  else if(previous.id)target=document.getElementById(previous.id);
  else if(action==='branch'||action==='relation')target=$('.crumbs .last');
  else if(action){
    target=[...document.querySelectorAll('[data-act]')].find(el=>
      el.dataset.act===action&&el.dataset.value===previous.dataset.value&&
      el.dataset.id===previous.dataset.id&&el.dataset.index===previous.dataset.index&&!el.disabled);
  }
  focusSection(target||$('#main h1'));
}
function render(){
  const focused=modal.open?null:document.querySelector(':focus-visible');
  deferredData=false;
  if(page!=='map')discardReplay();
  chrome();
  if(archive&&page==='voices'&&window.AtlasVoices){
    items=archive.rows;
    window.AtlasVoices.mount({t,esc,icon,displayDate,clock,duration,sourceLine,popup,close,toast});
  }
  else if(archive&&['library','prefs'].includes(page))$('#main').innerHTML=archiveIndex();
  else if(page==='library')$('#main').innerHTML=library();
  else if(page==='prefs')$('#main').innerHTML=settings();
  else {
    if(replay&&replay.key!==contextKey()){
      const {at,overview}=replay,citation=citationKey();
      discardReplay();offset=0;assignmentOffset=0;loadItems();replay=makeReplay(at,overview);restoreCitation(citation);
    }
    loadItems();
    const daily=page==='daily';
    $('#main').innerHTML='<div id="overview">'+periodHeader()+replayPanel()+(!replay&&onlySession?auditPanel(onlySession):'')+(daily||replay?'':archiveCounters())+(replay?'':liveBar())+
      (daily?dailyPanel():(source==='device'&&!replay?pagination():'')+
      '<div class="instruments '+(page==='transcript'?'compact':'')+'">'+(page==='map'?graphPanel():'')+dialPanel()+'</div>'+(replay?'':dailyLink()))+
      '</div><section id="readings">'+readings()+'</section>';
  }
  syncReplay();
  refreshRealtime();
  revealSelection();
  afterKeyboardRender(focused);
}
function archiveCounters(){
  if(!archive)return '';
  const cards=[['allTime',archive.rows.length,t('קטעים','Excerpts')],['library',archive.days.length,t('ימים','Days')],
    ['prefs',archive.projects.length,t('פרויקטים','Projects')],['actions',archive.actionCount,t('משימות','Actions')]];
  return '<div class="archive-stats">'+cards.map(([act,n,label])=>button(act,'<bdi>'+n+'</bdi>'+label,'stat'+active((act==='allTime'&&whole&&!pickedKind)||(act==='actions'&&whole&&pickedKind==='action')||page===act))).join('')+'</div>';
}
function archiveIndex(){
  const byDay=page==='library',list=byDay?archive.days:archive.projects;
  const start=indexPage*60,end=Math.min(start+60,list.length);
  return heading(byDay?t('ימים','Days'):t('פרויקטים','Projects'))+archiveCounters()+
    '<div class="archive-index">'+list.slice(start,end).map(g=>button(byDay?'dayView':'projectView',
        '<span><strong>'+esc(byDay?displayDate(g.first):g.key)+'</strong><small>'+
        (byDay?clock(g.first)+' – '+clock(g.last):displayDate(g.last))+'</small></span>'+
        '<span>'+g.n+' '+t('קטעים','excerpts')+'<small>'+g.actions+' '+t('משימות','actions')+'</small></span>',
        'index-row','data-value="'+esc(g.key)+'"')).join('')+'</div>'+
    (list.length?'':'<p class="empty">'+t('אין פרויקטים משויכים','No assigned projects')+'</p>')+
    (list.length>60?'<div class="paging">'+button('prevIndex',t('הקודם','Previous'),'soft',start?'':'disabled')+
      '<bdi>'+(start+1)+'–'+end+' / '+list.length+'</bdi>'+button('nextIndex',t('הבא','Next'),'soft',end<list.length?'':'disabled')+'</div>':'');
}
const hebrewActive=()=>engine.state==='ready'&&engine.hebrewState==='ready'&&engine.hebrewEnabled===true;
function waitingForAnalysis(){
  return t('כדי להתחיל תמלול אוטומטי במהלך ההקלטה, השהו והמשיכו. ניתן לתמלל שמע קודם דרך ניהול ההקלטה.',
    'Pause and resume to start automatic transcription during recording. Process earlier audio from Manage recording.');
}
function processing(){
  if(state.analysisWaitingForResume===true)return t('תמלול מההמשך הבא','Transcription on resume');
  if(engine.state==='ready')return (hebrewActive()?t('עברית בלבד','Hebrew only')+' · ':'')+t('מקטעים בתור לתמלול','Segments queued')+' · '+Number(engine.pending||0);
  if(engine.state==='loading')return t('המודלים בהכנה','Preparing models');
  if(engine.state==='error')return t('התמלול דורש בדיקה','Check speech settings');
  return t('שמע בלבד · התמלול כבוי','Audio only · transcription off');
}
function liveBar(){
  if(source!=='device'||!recording())return '';
  return '<div class="live-bar">'+button('record',icon('waveform')+'<bdi id="live-saved">'+duration(state.savedMs)+'</bdi>','link')+
    '<small id="processing">'+processing()+'</small>'+
    button('followLive',t('מעקב חי','Follow live')+'<i class="switch"></i>','toggle'+active(liveFollow),flag(liveFollow))+'</div>';
}
function pagination(){
  if(!offset&&!more)return '';
  const count=source==='file'?displayEnd-displayStart:allItems.length;
  return '<div class="paging">'+
    button('older',t('מוקדמים יותר','Older'),'soft',more?'':'disabled')+
    '<span>'+t('מוצגים קטעים','Showing excerpts')+' <bdi>'+(offset+(count?1:0))+'–'+(offset+count)+'</bdi> '+t('מהסוף','from latest')+'</span>'+
    button('newer',t('מאוחרים יותר','Newer'),'soft',offset?'':'disabled')+'</div>';
}
function periodHeader(){
  const unit=scale===0?'minute':scaleNames()[scale].toLowerCase();
  const prev=t(['הדקה הקודמת','השעה הקודמת','היום הקודם','השבוע הקודם','החודש הקודם','השנה הקודמת'][scale],'Previous '+unit);
  const next=t(['הדקה הבאה','השעה הבאה','היום הבא','השבוע הבא','החודש הבא','השנה הבאה'][scale],'Next '+unit);
  return '<div class="heading period"><div><span class="eyebrow">'+
    (replay?t('שחזור','Replay'):page==='map'?t('מפת הידע','Knowledge map'):page==='daily'?t('סקירה יומית','Daily review'):t('תמליל','Transcript'))+'<i></i>'+
    (archive?t('עותק מקומי','Local copy'):source==='demo'?t('נתונים בדיוניים','Fictional data'):source==='file'?t('תצוגה זמנית','Temporary view'):t('פרטי','Private'))+
    '</span><h1>'+button('calendar',frameName()+icon('calendar'),'date')+'</h1></div>'+
    '<div class="steps" dir="ltr">'+tool('prev','back',prev)+
    button('today',source==='demo'||archive?t('עוגן','Reset'):t('היום','Today'))+
    tool('next','next',next)+'</div></div>';
}
// One pass for both the topic ring and all of its visible children. Deduplicate shared paths per row.
function topicIndex(rows){
  if(assignments&&rows===items)rows=assignments;
  const key=JSON.stringify(topic),cached=topicStats.get(rows);
  if(cached?.key===key)return cached;
  const root=new Map();
  for(const row of rows)for(const path of row.topics){
    if(!matches(path,topic))continue;
    let node=root;
    for(let i=topic.length;i<Math.min(path.length,topic.length+2);i++){
      const label=path[i];
      let entry=node.get(label);
      if(!entry){entry={n:0,children:new Map()};node.set(label,entry)}
      if(entry.last!==row){entry.n+=rows===assignments?row.weight:1;entry.last=row}
      node=entry.children;
    }
  }
  const rank=map=>Array.from(map,([name,entry])=>[name,entry.n]).sort((a,b)=>b[1]-a[1]);
  const index={key,root,rank,branches:rank(root)};
  topicStats.set(rows,index);return index;
}
function children(rows,branch){
  const index=topicIndex(rows);
  if(branch.length===topic.length)return index.branches;
  const entry=index.root.get(branch.at(-1));
  if(!entry)return [];
  if(!entry.sorted)entry.sorted=index.rank(entry.children);
  return entry.sorted;
}
const palette=['#edbc74','#8cd6c0','#a9bde8','#ef9e8c','#cdabe2','#aed477'];
const short=(s,len=12)=>[...s].length>len?[...s].slice(0,len-1).join('')+'…':s;
const attrPath=path=>'data-path="'+esc(JSON.stringify(path))+'"';
function tree(rows,branch=[],depth=0){
  const branches=children(rows,branch);
  const key=JSON.stringify([branch,rows.length,focus,query]);
  if(!depth&&(key!==treeKey||treePage*50>=branches.length)){treeKey=key;treePage=0}
  const start=depth?0:treePage*50,end=depth?12:start+50;
  const body=branches.slice(start,end).map(([child,n],idx)=>{
    const path=[...branch,child],inner=depth?'':tree(rows,path,depth+1);
    const count=assignments?t('שיוכים','topic links'):t('קטעים','excerpts');
    const line=button('branch','<span dir="auto">'+esc(child)+'</span><bdi>'+n+'</bdi>','tree-link',attrPath(path)+
      ' aria-label="'+esc(child+' · '+count+' '+n)+'" aria-keyshortcuts="ArrowLeft ArrowRight ArrowDown ArrowUp Home End"');
    const id='branch-'+idx;
    const fold=inner?tool('fold','next',t('תתי־נושאים של ','Subtopics of ')+child,'topic-fold',
      'aria-expanded="true" aria-controls="'+id+'"'):'';
    return '<li style="--ink:'+palette[idx%palette.length]+'"><div class="tree-row">'+fold+line+'</div>'+
      (inner?'<ul role="list" id="'+id+'" aria-label="'+esc(child)+'">'+inner+'</ul>':'')+'</li>';
  }).join('');
  if(depth)return body+(branches.length>end?'<li>'+button('branch','+'+(branches.length-end)+' '+t('נושאים','topics'),'link',attrPath(branch))+'</li>':'');
  return body+(branches.length>50?'<li class="paging">'+
    button('treePrev',t('הקודם','Previous'),'soft',treePage?'':'disabled')+
    '<bdi>'+(start+1)+'–'+Math.min(end,branches.length)+' / '+branches.length+'</bdi>'+
    button('treeNext',t('הבא','Next'),'soft',end<branches.length?'':'disabled')+'</li>':'');
}
function foldTopic(control){
  const group=document.getElementById(control.getAttribute('aria-controls'));
  if(!group)return;
  group.hidden=!group.hidden;
  control.setAttribute('aria-expanded',String(!group.hidden));
}
function topicKey(e){
  const row=e.target.closest('.tree-row');
  if(!row||!['ArrowDown','ArrowUp','ArrowRight','ArrowLeft','Home','End'].includes(e.key))return;
  e.preventDefault();
  const fold=row.querySelector('.topic-fold');
  if(e.key===(english?'ArrowRight':'ArrowLeft')){
    if(fold?.getAttribute('aria-expanded')==='false')foldTopic(fold);
    else focusSection(row.nextElementSibling?.querySelector('.tree-link'));
  }else if(e.key===(english?'ArrowLeft':'ArrowRight')){
    if(fold?.getAttribute('aria-expanded')==='true')foldTopic(fold);
    else focusSection(row.closest('ul').previousElementSibling?.querySelector('.tree-link'));
  }else{
    const links=[...document.querySelectorAll('.tree-link')].filter(el=>!el.closest('[hidden]'));
    const i=links.indexOf(row.querySelector('.tree-link'));
    const pos={ArrowDown:i+1,ArrowUp:i-1,Home:0,End:links.length-1}[e.key];
    focusSection(links[Math.max(0,Math.min(pos,links.length-1))]);
  }
}
const radial=(x,y,r,angle)=>[+(x+r*Math.sin(angle)).toFixed(2),+(y-r*Math.cos(angle)).toFixed(2)];
// An arc always represents at least one shared excerpt. A thread must be inspectable, never decorative.
function sharedEdges(branches,positions){
  if(related.length||assignments)return '';
  const links=[],counts=new Uint32Array(36);
  const ids=new Map(branches.map(([name],i)=>[name,i]));
  if(replay?.history){
    for(let a=0;a<branches.length;a++)for(let b=a+1;b<branches.length;b++){
      counts[6*a+b]=replay.history.edge(branches[a][2],branches[b][2],matchedCount);
    }
  }else for(const row of items){
    let mask=0;
    for(const path of row.topics){
      const bit=ids.get(path[topic.length]);
      if(bit!==undefined&&matches(path,topic))mask|=1<<bit;
    }
    if((mask&(mask-1))===0)continue;
    for(let a=0;a<branches.length;a++)if(mask&(1<<a))
      for(let b=a+1;b<branches.length;b++)if(mask&(1<<b))counts[6*a+b]++;
  }
  for(let a=0;a<branches.length;a++)for(let b=a+1;b<branches.length;b++){
    const pair=[branches[a][0],branches[b][0]];
    const count=counts[6*a+b];
    if(count)links.push({a,b,pair,count});
  }
  return links.sort((x,y)=>y.count-x.count).slice(0,3).map(({a,b,pair,count})=>{
    const [x,y]=positions[branches[a][2]??a],[u,v]=positions[branches[b][2]??b];
    const mx=(x+u)/2,my=(y+v)/2;
    const distance=Math.max(1,Math.hypot(u-x,v-y));
    const away=(v-y)*(mx-250)+(x-u)*(my-160)>0?1:-1;
    const bend=Math.hypot(mx-250,my-160)<65?181:45;
    const cx=mx+(v-y)/distance*bend*away,cy=my+(x-u)/distance*bend*away;
    const label=pair.join(' + ')+' · '+count;
    // Keep the accessible hit target on the badge. The center of the curve's
    // bounding box can fall on the unrelated source hub.
    return '<path aria-hidden="true" pointer-events="none" d="M'+x+' '+y+' Q'+cx+' '+cy+' '+u+' '+v+'" fill="none" stroke="#9bcfc3" stroke-dasharray="4 6" stroke-width="1.5" opacity=".7"/>'+
      '<g class="node relation" transform="translate('+((mx+cx)/2)+' '+((my+cy)/2)+')" role="button" tabindex="-1" aria-label="'+esc(label)+'" data-act="relation" data-path="'+esc(JSON.stringify(pair))+'"><title>'+esc(label)+'</title>'+
      '<circle r="23" fill="transparent"/><circle r="'+(count>99?15:11)+'" class="orb"/><text y="4" class="count" style="font-size:'+Math.min(12,43/String(count).length)+'px">'+count+'</text></g>';
  }).join('');
}
function topicTotal(){
  return replay?.history?replay.history.total(matchedCount):children(items,topic).length;
}
function chart(){
  if(!items.length)return emptyReadings();
  if(treeView)return '<ul role="list" class="tree" aria-label="'+t('היררכיית נושאים','Topic hierarchy')+'">'+
    (tree(items,topic)||'<li>'+button('evidence',t('לקריאת הקטעים','Read excerpts'),'soft')+'</li>')+'</ul>';
  const history=replay?.history;
  const branches=history?history.active(matchedCount):children(items,topic);
  const positions=[[355,87],[135,230],[124,85],[366,233],[250,36],[250,282]];
  let paths='',nodes='',stars='';
  let seed=42;
  const random=()=>{seed=seed*16807%2147483647;return seed/2147483647};
  for(let i=0;i<148;i++){
    const x=Math.round(random()*498),y=Math.round(random()*318);
    stars+='<circle cx="'+x+'" cy="'+y+'" r="'+(i%5===0?1.2:.6)+'" opacity="'+(.12+random()*.42).toFixed(2)+'"/>';
  }
  branches.slice(0,6).forEach(([label,n,slot],rank)=>{
    const index=slot??rank;
    const capacity=history?history.lanes[index].positions.length:matchedCount;
    const [x,y]=positions[index],path=[...topic,label],shade=palette[index],r=12+8*Math.sqrt(Math.min(1,n/Math.max(1,capacity)));
    let satellites='';
    const leaves=history?history.children(index,matchedCount):children(items,path);
    const direction=Math.atan2(x-250,160-y);
    leaves.slice(0,5).forEach(([leaf,count],j)=>{
      const angle=direction+(j-(Math.min(5,leaves.length)-1)/2)*.69;
      const [a,b]=radial(x,y,index<4?42+j%2*13:22,angle);
      const point=[Math.max(19,Math.min(a,481)),Math.max(16,Math.min(b,304))];
      if(index<4){
        paths+='<path stroke="'+shade+'" stroke-opacity=".45" d="M'+x+' '+y+'L'+point.join(' ')+'"/>';
        satellites+='<g class="node satellite" tabindex="-1" role="button" aria-label="'+esc(leaf+' · '+label+' · '+count)+'" data-act="branch" '+attrPath([...path,leaf])+' transform="translate('+point.join(' ')+')"><title>'+esc(leaf)+' · '+count+'</title><circle r="16" fill="transparent"/><circle r="'+(3+Math.min(count,4))+'" fill="#102528" stroke="'+shade+'" stroke-width="1.7"/><circle r="1.6" fill="'+shade+'"/></g>';
      }
    });
    paths+='<path stroke="'+shade+'" stroke-width="'+(1+Math.min(1,n/Math.max(1,capacity))*2)+'" stroke-opacity=".6" d="M250 160 Q'+(250+(x-250)*.63)+' '+(160+(y-160)*.24)+' '+x+' '+y+'"/>';
    const labelY=y>160?-r-10:r+22;
    const current=citesBranch(label);
    const cue=current?'<circle class="cited-ring" r="'+(r+6)+'" fill="none" stroke="'+shade+'" stroke-width="2" stroke-dasharray="3 3"/>':'';
    nodes+=satellites+'<g class="node root-node'+(current?' cited':'')+'" role="button" tabindex="-1" aria-label="'+esc(label)+' · '+n+
      (current?t(' · בקטע הנוכחי',' · current excerpt'):'')+'" data-act="branch" '+attrPath(path)+' transform="translate('+x+' '+y+')" style="--ink:'+shade+'"><title>'+esc(label)+'</title><circle r="'+(r+13)+'" fill="url(#aura'+index+')"/>'+cue+'<circle class="orb" r="'+r+'"/><text class="count" y="5" style="font-size:'+Math.min(15,2.8*r/String(n).length)+'px">'+n+'</text><text y="'+labelY+'" class="node-label">'+esc(short(label,10))+'</text></g>';
  });
  const center=topic.length&&branches.length&&!assignments?topic.at(-1):t('קטעים','excerpts');
  return '<svg viewBox="0 0 500 320" class="constellation" role="group" aria-label="'+t('נושאים וקשרים','Topics and links')+'">'+
    '<defs>'+palette.map((c,i)=>'<radialGradient id="aura'+i+'"><stop stop-color="'+c+'" stop-opacity=".64"/><stop offset="1" stop-color="'+c+'" stop-opacity="0"/></radialGradient>').join('')+'</defs>'+
    '<g fill="#c7ebe9">'+stars+'</g><g stroke="#6c9da3" stroke-opacity=".24" fill="none">'+
    [65,113,151,201].map((r,i)=>'<circle cx="250" cy="160" r="'+r+'" stroke-dasharray="'+(i%2?'1 5':'0')+'"/>').join('')+
    '<path d="M250 4v312M10 160h480" stroke-dasharray="8 6"/>'+paths+'</g>'+sharedEdges(branches.slice(0,6),positions)+nodes+
    '<g class="node hub" role="button" tabindex="0" data-act="evidence" aria-describedby="graph-help" aria-label="'+t('קריאת קטעי המקור','Read source excerpts')+' · '+matchedCount+'" transform="translate(250 160)">'+
    '<circle r="54" fill="url(#aura0)"/><circle r="46" fill="none" stroke="#eabb70" stroke-width="3" stroke-dasharray="1 5"/><circle class="orb" r="39"/>'+
    '<text y="3" class="total" style="font-size:'+Math.min(29,110/String(matchedCount).length)+'px">'+matchedCount+'</text><text y="21" class="unit">'+esc(short(center,8))+'</text></g></svg>'+
    '<span class="key-hint" id="graph-help"><bdi id="graph-cue" aria-hidden="true"></bdi>'+t('חצים למעבר בין נושאים וקשרים, Home למרכז ו־Enter לפתיחה.',
      'Use arrows to explore topics and links, Home for the center, and Enter to open.')+'</span>'+
    (topicTotal()>Math.min(6,branches.length)?button('tree','+'+(topicTotal()-Math.min(6,branches.length))+' '+t('נושאים','topics'),'link extra'):'');
}
function graphPanel(){
  const paths=assignments&&(assignmentMore||assignmentOffset);
  const count=topicTotal();
  const terminal=topic.length&&items.length&&!count&&!paths&&!treeView;
  return '<section class="chart"><div class="chart-tools"><div class="crumbs'+(related.length?' paired':'')+'"'+
    (topic.length?' role="group" aria-label="'+t('נתיב הנושא','Topic path')+'"':'')+'>'+
    (topic.length?button('rootTopic',t('הכול','All'),'link')+topic.map((part,i)=>'<span>·</span>'+
      button('branch','<bdi>'+esc(i===topic.length-1?part:short(part))+'</bdi>',i===topic.length-1?'last':'link',attrPath(topic.slice(0,i+1))+
        ' aria-label="'+esc(part)+'" title="'+esc(part)+'"'+(i===topic.length-1?' aria-current="location"':''))).join('')+
    (related.length?button('clearRelated','+ <bdi>'+esc(short(related.at(-1)))+'</bdi>'+icon('close'),'link',
      'aria-label="'+esc(t('הסרת נושא קשור','Remove related topic')+' · '+related.at(-1))+'" title="'+esc(related.at(-1))+'"'):''):
    '<span class="subtle">'+(assignments?t('במרכז קטעים, בענפים שיוכי נושא','Excerpts in center, topic links on branches'):t('בחירת נושא מציגה מקורות','Select a topic to trace its sources'))+'</span>')+'</div>'+
    tool('tree',treeView?'map':'list',treeView?t('מפה','Map'):t('היררכיית נושאים','Topic hierarchy'),'thin')+'</div>'+
    '<div class="sky">'+chart()+'</div><div class="chart-foot">'+
    (terminal?button('evidence',icon('transcript')+t('למקור','Sources'),'link leaf-source'):
      '<span>'+icon('layers')+count+' '+t('נושאים','topics')+'</span>')+
    (!replay&&!returnPoint&&items.length?button('replay',icon('play')+t('שחזור','Replay'),'link start-replay'):'')+
    button('cumulative',(replay?t('כולל תקופות קודמות','Include earlier periods'):t('מצטבר','Cumulative'))+'<i class="switch"></i>','toggle'+active(cumulative),flag(cumulative)+(whole?' disabled':''))+'</div>'+
    (paths?'<div class="paging path-pages">'+button('pathsPrev',t('הקודם','Previous'),'soft',assignmentOffset?'':'disabled')+
      '<span>'+t('עמוד שיוכים','Path page')+' '+(assignmentOffset/100+1)+'</span>'+
      button('pathsNext',t('הבא','Next'),'soft',assignmentMore?'':'disabled')+'</div>':'')+'</section>';
}
function dialInfo(){
  const d=new Date(focus);
  const month=displayDate(focus,{month:'long'}),year=String(d.getFullYear());
  if(scale===3){
    const monday=frame()[0],thursday=new Date(monday);
    thursday.setDate(thursday.getDate()+3);
    const isoYear=thursday.getFullYear();
    const first=y=>frame(+new Date(y,0,4,12),3)[0];
    const weeks=Math.round((first(isoYear+1)-first(isoYear))/604800000);
    const index=Math.round((monday-first(isoYear))/604800000);
    return [two(index+1),t('שבוע','Week')+' · '+isoYear,weeks,index];
  }
  return [
    [clock(focus),displayDate(focus,{day:'numeric',month:'short'}),60,d.getMinutes()],
    [two(d.getHours())+':00',displayDate(focus,{day:'numeric',month:'short'}),24,d.getHours()],
    [two(d.getDate()),month+' · '+year,new Date(d.getFullYear(),d.getMonth()+1,0).getDate(),d.getDate()-1],
    null,
    [month,year,12,d.getMonth()],
    [year,t('שנה','YEAR'),10,d.getFullYear()%10]
  ][scale];
}
// The engraved ring is indexed from zero, but day, week and month start at one.
// Keep both the initial slider value and pointer updates aligned with the date.
function dialBase(index){
  return scale===5?new Date(focus).getFullYear()-index:scale>=2?1:0;
}
function dial(){
  const [number,subtitle,divisions,index]=dialInfo();
  const base=dialBase(index);
  let ticks='',nums='';
  const count=divisions*(divisions<=12?10:divisions<=31?5:2);
  const gap=divisions>31?5:divisions>24?3:divisions>12?2:1;
  const angle=-index/divisions*360;
  for(let i=0;i<count;i++){
    const major=i%(count/divisions)===0;
    ticks+='<path class="'+(major?'long':'short')+'" d="M150 45v'+(major?12:5)+'" transform="rotate('+(i/count*360)+' 150 150)"/>';
  }
  for(let i=0;i<divisions;i+=gap){
    const [x,y]=radial(150,150,81,(i-index)/divisions*Math.PI*2);
    nums+='<text x="'+x+'" y="'+(y+3.2)+'">'+two(i+([2,3,4].includes(scale)?1:0))+'</text>';
  }
  return '<div id="dial" role="slider" aria-describedby="dial-help" aria-keyshortcuts="ArrowLeft ArrowRight ArrowUp ArrowDown Home End + -" aria-valuetext="'+esc(frameName())+'" aria-label="'+t('מחוג הזמן','Time dial')+'" aria-valuemin="'+base+'" aria-valuemax="'+(base+divisions-1)+'" aria-valuenow="'+(base+index)+'" tabindex="0">'+
    '<svg viewBox="0 0 300 300" aria-hidden="true"><defs>'+
    '<linearGradient id="metal" x1="0" y1="0" x2="0.73" y2="1"><stop stop-color="#ffe0a9"/><stop offset=".32" stop-color="#b58c58"/><stop offset=".6" stop-color="#594533"/><stop offset=".82" stop-color="#d4a96b"/><stop offset="1" stop-color="#654728"/></linearGradient>'+
    '<linearGradient id="rim" x1="0" y1="0" x2=".5" y2="1"><stop stop-color="#657478"/><stop offset=".25" stop-color="#142729"/><stop offset=".65" stop-color="#091113"/><stop offset="1" stop-color="#495459"/></linearGradient>'+
    '<radialGradient id="glass" cx=".4" cy=".28" r=".8"><stop stop-color="#23383a"/><stop offset="1" stop-color="#071214"/></radialGradient>'+
    '</defs><circle cx="150" cy="150" r="144" fill="#071012" stroke="#536262"/>'+
    '<circle cx="150" cy="150" r="138" fill="url(#rim)" stroke="#050c0d" stroke-width="4"/>'+
    '<g transform="rotate('+angle+' 150 150)"><circle cx="150" cy="150" r="132" fill="none" stroke="#080f10" stroke-width="10" stroke-dasharray="1.5 3.1"/>'+
    '<circle cx="150" cy="150" r="124" fill="url(#metal)"/><circle cx="150" cy="150" r="116" fill="url(#glass)" stroke="#241d19" stroke-width="2"/>'+
    '<circle cx="150" cy="150" r="110" fill="none" stroke="#6c6250"/>'+ticks+'</g>'+
    '<g class="engraved">'+nums+'</g><path d="M143 29h14l-7 20Z" fill="#ff9b64" stroke="#281d15" stroke-width="1"/>'+
    '<circle cx="150" cy="150" r="70" fill="url(#glass)" stroke="url(#metal)" stroke-width="1"/>'+
    '<path d="M138 112h24M138 188h24" stroke="#b39160"/><circle cx="150" cy="112" r="2.3" fill="#e2b66d"/>'+
    '<text class="dial-value" x="150" y="155" style="font-size:'+(number.length>5?20:number.length>2?29:48)+'px">'+esc(number)+'</text>'+
    '<text class="dial-sub" x="150" y="176">'+esc(subtitle)+'</text></svg></div>';
}
function scaleControls(){
  return '<div class="scales" role="group" aria-label="'+t('יחידת זמן','Time scale')+'">'+
    scaleNames().map((name,i)=>button('scale',name,'scale'+active(i===scale),
      'data-value="'+i+'" '+flag(i===scale)+(i?'':' aria-label="'+t('דקה','Minute')+'"'))).join('')+'</div>';
}
function dialPanel(){
  if(replay?.history)return topicHistory();
  return '<section class="time-machine">'+(page==='map'?'<div class="dial-box">'+dial()+
    '<div class="rotor-hint">'+icon('reset')+t('סיבוב בזמן','Turn to travel')+'</div>'+
    '<small class="key-hint" id="dial-help">'+t('חצים לסיבוב, Home ו־End לקצוות, פלוס ומינוס לשינוי הטווח.',
      'Use arrows to turn, Home and End for the limits, and plus or minus to zoom.')+'</small></div>':'')+scaleControls()+'</section>';
}
function topicHistory(){
  const history=replay.history;
  const scale=scaleControls();
  const stop=matchedCount,before=Math.min(history.before,stop);
  const ratio=(replay.at-replay.first)/Math.max(1,replay.last-replay.first);
  const lanes=history.lanes.map(lane=>{
    const count=AtlasTopicHistory.bound(lane.positions,stop),current=Math.max(0,count-lane.before);
    const title=count?lane.name:t('טרם הופיע','Not yet seen');
    let used=0,marks='';
    for(let bin=0;bin<history.bins;bin++){
      const n=lane.bins[bin],active=Math.max(0,Math.min(n,current-used));
      const height=x=>x?4+Math.round(22*Math.sqrt(x/lane.peak)):0;
      const rect=(h,opacity)=>'<rect x="'+(bin*10+1)+'" width="8" y="'+(28-h)+'" height="'+h+'" rx="1.5" opacity="'+opacity+'"/>';
      if(n>active)marks+=rect(height(n),.22);
      if(active)marks+=rect(height(active),1);
      used+=n;
    }
    const pos=Math.max(1,Math.min(319,Math.round(320*ratio)));
    const track='<svg viewBox="0 0 320 32" preserveAspectRatio="none" aria-hidden="true">'+
      '<path d="M0 29H320" stroke="#395151"/>'+marks+'<path d="M'+pos+' 1v30" stroke="#f7edc7" stroke-width="1.5"/></svg>';
    const cited=citesBranch(lane.name);
    const selected=replay.citation?.path[topic.length]===lane.name;
    const source=selected&&cited?button('historySource',icon('transcript')+t('פרטי מקור','Source details')+
      '<bdi>'+esc(replayClock(replay.at))+'</bdi>','history-source',
      'id="history-source" aria-haspopup="dialog" aria-controls="modal"'):
      selected?'<small class="history-missing" id="history-source">'+citationGone()+'</small>':'';
    const guidance=t('מעבר בין אזכורים','Jump between mentions')+' · '+title+
      ' · '+t('אזכורים בטווח','Mentions in window')+' '+current+
      (cited?t(' · בקטע הנוכחי',' · current excerpt'):'');
    return '<div class="history-row'+(cited?' cited':'')+'" style="--ink:'+palette[lane.id]+'" data-earlier="'+lane.before+'" data-current="'+current+'">'+
      button('branch','<i></i><span>'+esc(title)+'</span>','history-name',
        count?attrPath([...topic,lane.name])+' title="'+esc(lane.name)+'"':'disabled')+
      button('historyTrack',track,'history-track','dir="ltr" data-value="'+lane.id+'" aria-label="'+esc(guidance)+'" title="'+esc(guidance)+
        '" aria-describedby="history-help'+(selected?' history-source':'')+'" aria-keyshortcuts="ArrowLeft ArrowRight Home End"'+(used?'':' disabled'))+
      '<bdi>'+(lane.before?lane.before+' + ':'')+current+'</bdi>'+source+'</div>';
  }).join('');
  const stamp=ms=>replay.last-replay.first<3600000?clock(ms)+':'+two(new Date(ms).getSeconds()):
    replay.last-replay.first<86400000?clock(ms):displayDate(ms,{day:'numeric',month:'short',year:'2-digit'});
  return '<section id="topic-history"><div class="history-head"><h2>'+icon('layers')+t('נושאים לאורך הזמן','Topics over time')+'</h2>'+
    '<small>'+tagHistoryCounts(before,stop-before)+'</small></div>'+
    (lanes?'<div class="history-lanes">'+lanes+'</div><div class="history-axis" dir="ltr"><bdi>'+stamp(replay.first)+'</bdi><bdi>'+stamp(replay.last)+'</bdi></div>'+
      '<p id="history-help">'+t('בחירת שם פותחת תתי־נושאים. בחרו עמודה או עברו בחצים בין אזכורים. עמודות חיוורות מסמנות אזכורים מאוחרים יותר.',
        'Select a name for subtopics. Select a bar or use the arrow keys to seek a mention. Faint bars show later mentions.')+'</p>':
      '<p>'+t('הגעתם למקורות ברמה זו.','No deeper topics in this selection.')+'</p>')+scale+'</section>';
}
function tagHistoryCounts(before,current){
  return (before?'<bdi>'+before+'</bdi> '+t('קודמים','earlier')+' + ':'')+
    '<bdi>'+current+'</bdi> '+t('בטווח','in window');
}
function seekLane(button,key,x){
  if(!replay?.history)return;
  pauseReplay();
  let at=replay.at;
  if(key==='near'){
    const rect=button.getBoundingClientRect();
    const position=(x-rect.left)/rect.width;
    const edge=.5/replay.history.bins;
    // The drawn first and last bars are inset by half a bin. Keep both endpoints selectable.
    at=replay.first+(position<=edge?0:position>=1-edge?1:position)*(replay.last-replay.first);
  }
  const slot=Number(button.dataset.value);
  const point=replay.history.time(slot,at,key);
  if(point==null)return;
  replay.citation={at:point,path:[...topic,replay.history.lanes[slot].name],scope:citationScope()};
  replay.seek(point);paintCursor();
  $('#history-source')?.closest('.history-row').scrollIntoView({block:'nearest'});
}
function timeline(){
  const [from,to]=whole?[archive.rows[0].startedAt,archive.rows.at(-1).startedAt+1]:frame(),bars=Array(72).fill(0),points=[];
  // Reuse the six visible map slots. Each row contributes at most once per
  // slot, even with several matching child paths. No per-cell excerpt lists.
  const ranked=page==='map'&&!treeView?children(items,topic).slice(0,6):[];
  const slots=new Map(ranked.map(([name],slot)=>[name,slot]));
  const mentions=new Uint32Array(bars.length*6);
  const unit=scaleNames()[whole?2:Math.max(0,scale-1)];
  for(const i of items)if(i.startedAt>=from&&i.startedAt<to){
    const idx=Math.floor((i.startedAt-from)/(to-from)*bars.length);
    bars[idx]++;points[idx]??=i.startedAt;
    if(!slots.size)continue;
    let seen=0;
    for(const path of i.topics){
      const slot=slots.get(path[topic.length]);
      if(slot===undefined||seen&(1<<slot)||!matches(path,topic))continue;
      seen|=1<<slot;mentions[idx*6+slot]++;
    }
  }
  const high=Math.max(1,...bars),first=items.find(i=>i.startedAt>=from),firstBar=bars.findIndex(n=>n);
  const labels=whole?[from,Math.floor((from+to)/2),to-1].map(d=>to-from<86400000?clock(d):displayDate(d,{day:'numeric',month:'short',year:'2-digit'})):
    scale===5?[t('ינו׳','Jan'),t('יולי','Jul'),t('דצמ׳','Dec')]:scale===4?['01','15',String(new Date(to-1).getDate())]:
    scale===3?[from,from+Math.floor((to-from)/2),to-1].map(ms=>displayDate(ms,{weekday:'short',day:'numeric'})):
    scale===2?['00:00','12:00','24:00']:scale===1?[clock(from),clock(from+1800000),clock(to)]:['00s','30s','60s'];
  return '<div class="timeline" dir="ltr"><div class="bars" id="bars" role="group" aria-label="'+t('צפיפות קטעים לאורך הזמן','Excerpt density over time')+'">'+
    bars.map((n,idx)=>{
      const at=points[idx]??from+Math.ceil(idx*(to-from)/bars.length);
      const stamp=displayDate(at)+' '+clock(at)+(!scale?':'+two(new Date(at).getSeconds()):'');
      let lead=-1,count=0;
      for(let slot=0;slot<ranked.length;slot++){
        const hits=mentions[idx*6+slot];
        if(hits>count){lead=slot;count=hits}
      }
      const branch=lead>=0?ranked[lead][0]:'';
      const detail=(n===1?t('קטע אחד','1 excerpt'):n+' '+t('קטעים','excerpts'))+' · '+t('טווח הבא','Next scale')+' · '+unit;
      const name=stamp+' · '+detail+(branch?' · '+branch:'');
      return button('interval','<i style="height:'+Math.ceil(n?26*Math.sqrt(n/high)+4:3)+'px"></i>',n?'filled':'',
       'data-value="'+at+'" aria-label="'+esc(name)+'" title="'+esc(name)+'" data-stamp="'+esc(stamp)+'" data-detail="'+esc(detail)+
       '" data-branch="'+esc(branch)+'"'+(lead>=0?' style="--ink:'+palette[lead]+'"':'')+' tabindex="'+(idx===firstBar?'0':'-1')+'"');
    }).join('')+(first?'<i class="head" style="left:'+Math.max(0,Math.min(100,((replay?.at??focus)-from)*100/(to-from)))+'%"></i>':'')+
    '</div><div class="ticks">'+labels.map(x=>'<bdi>'+x+'</bdi>').join('')+'</div></div>';
}
function filterTags(day){
  const path=p=>day?p.join(' / '):p.at(-1);
  const tags=[...(topic.length?[['rootTopic',path(topic)]]:[]),...(related.length?[['clearRelated','+ '+path(related)]]:[]),...(query?[['clearSearch','“'+query+'”']]:[]),
    ...(project?[['clearProject',project]]:[]),...(speaker?[['clearSpeaker',t('סינון קול','Voice filter')]]:[]),
    ...(relevance?[['clearRelevance','≥ '+Math.round(relevance*100)+'%']]:[]),
    ...(decision&&page!=='daily'?[['clearVote',t('מצב בדיקה','Review status')]]:[]),
    ...(onlySession?[['clearSession',t('הקלטה אחת','One recording')]]:[])];
  return tags.map(([act,label])=>button(act,'<bdi>'+esc(label)+'</bdi>'+icon('close'),'chip active removable',
    'aria-label="'+esc(t('הסרת מסנן','Remove filter')+' · '+label)+'"')).join('');
}
function filters(){
  return '<div class="filters">'+tool('filters','prefs',t('מסננים','Filters'),'filter-button'+active(!!(relevance||project||speaker)))+
    '<div class="filter-choices">'+(page==='daily'?'':filterTags(false))+
    Object.entries({'':t('הכול','All'),...kinds()}).map(([key,label])=>
      button('kind',label,'chip'+active(pickedKind===key),'data-value="'+key+'" '+flag(pickedKind===key))).join('')+'</div></div>';
}
function emptyReadings(){
  if(bridgeError)return '<div class="empty">'+icon('transcript')+'<p>'+esc(bridgeError)+'</p></div>';
  if(page==='daily')return '<div class="empty">'+icon('check')+'<p>'+t('אין קטעים בקטגוריה זו.','No excerpts in this category.')+'</p>'+button('clear',t('כל הקטעים ביום הזה','All excerpts this day'),'soft')+'</div>';
  const filtered=!!(query||topic.length||pickedKind||relevance||speaker||project||onlySession);
  if(source==='device'&&!filtered&&!sessions.length&&!recording()){
    return '<div class="empty welcome">'+icon('waveform')+'<h2>'+t('הקלטה ראשונה','First recording')+'</h2>'+
      '<p>'+t('שמע נשמר במכשיר במקטעים. אפשר להוסיף תמלול מקומי בהגדרות.','Audio is saved in segments on your phone. Enable offline transcription in Settings.')+'</p>'+
      '<div class="actions">'+button('record',icon('mic')+t('הקלטה','Record'),'record-start')+
      button('prefs',t('תמלול','Speech settings'),'soft')+'</div>'+button('demo',t('פתיחת הדגמה בדיונית','Explore a fictional demo'),'link')+'</div>';
  }
  if(source==='device'&&!filtered&&recording()){
    return '<div class="empty">'+icon('waveform')+'<p>'+t('עדיין אין קטעי תמלול בטווח הזמן הזה.','No transcript excerpts in this interval yet.')+'</p>'+
      (engine.state==='ready'?'':button('prefs',t('הגדרות תמלול','Speech settings'),'soft'))+'</div>';
  }
  return '<div class="empty">'+icon('map')+'<p>'+t('אין קטעים בטווח הזה','No excerpts in this range')+'</p>'+
    (filtered?button('clear',t('איפוס מסננים','Clear filters'),'soft'):source==='device'?
      button('library',t('לארכיון ההקלטות','Recording library'),'soft')+
      button('demo',t('פתיחת הדגמה','Explore a demo'),'link'):
      button('today',t('חזרה לנתונים','Back to data'),'soft'))+'</div>';
}
function wordingState(row){
  return !row?.verified?'draft':source==='device'?'checked':source==='file'?'file':'fictional';
}
function sourceLine(row){
  const revision=Number.isSafeInteger(row.revision)?row.revision:0;
  const state=wordingState(row);
  const label=state==='checked'?t('תמליל מאומת · נבדק מול השמע','Verified transcript · checked against audio'):
    state==='file'?t('מסומן כמאומת בקובץ','Marked verified by file'):state==='fictional'?t('תמליל מאומת','Verified transcript'):
    revision?t('גרסה ערוכה · לא מאומתת','Edited version · unverified'):
    row.model==='import'?t('תמליל מיובא · לא מאומת','Imported transcript · unverified'):
    t('תמלול משוער · לא מאומת','Transcript hypothesis · unverified');
  const language=/^[a-z]{2,3}(?:-[A-Za-z]{2,4})?$/.test(row.language||'')?' lang="'+row.language+'"':'';
  return '<div class="original" data-wording="'+state+'" role="group" aria-label="'+t('נוסח התמליל','Transcript wording')+'"><span class="source-label">'+
    icon(state==='checked'?'check':'transcript')+(source==='demo'?t('דוגמה בדיונית · ','Fictional · '):'')+label+'</span>'+
    (turns.valid(row)?turns.render(row,language,source==='file'):row.text.trim()?'<blockquote dir="auto"'+language+'>'+esc(row.text)+'</blockquote>':
    '<p class="subtle">'+t('זוהה קול ללא תמלול','Speech detected without a transcript')+'</p>')+'</div>';
}
function decisionTag(row){
  if(row.decision==='accepted')return '<span class="tag accepted">'+t('הצעה אושרה','Accepted proposal')+'</span>';
  if(row.decision==='rejected')return '<span class="tag warn">'+t('הצעה נדחתה','Rejected proposal')+'</span>';
  return '';
}
function fallbackLabel(row,details=false){
  if(details&&row.acousticReview===true&&row.reviewFallback!==true)
    return '<p>'+t('בוצעה בדיקת קולות ניסיונית נוספת. השיוך נשאר השערה.','Experimental speaker review ran. Attribution remains a hypothesis.')+'</p>';
  if(row.reviewFallback!==true)return '';
  return details?'<p class="review-fallback">'+t('הבדיקה הנוספת לא הייתה זמינה לקטע זה. שיוך הקול מבוסס על הניתוח הרגיל בלבד ואינו מוכיח זהות.',
    'Speaker review was unavailable for this excerpt. Standard analysis was used. It cannot prove identity.')+'</p>':
    '<span class="tag warn review-fallback">'+t('ניתוח קולי רגיל בלבד','Standard voice analysis only')+'</span>';
}
function reviewButtons(row,index){
  if(archive)return '<div class="revision-tools"><a href="#e-'+row.anchor+'" dir="ltr" class="anchor">#e-'+row.anchor+'</a>'+
    decisionTag(row)+(row.part!=null?'<small>'+t('חלק','Part')+' <bdi>'+esc(row.part)+'</bdi></small>':'')+
    (archive.media(row)&&Number.isFinite(row.partOffsetMs)?button('localAudio',icon('play')+t('קובץ מקומי','Local audio'),'link','data-index="'+index+'"'):'')+'</div>';
  if(source==='file')return '';
  return '<div class="revision-tools">'+button('review',t('בדיקה ועריכה','Review'),'link','data-index="'+index+'"')+
    button('history',icon('time')+t('היסטוריה','History')+' · '+(Number(row.revision)||0),'link','data-index="'+index+'"')+
    decisionTag(row)+'</div>';
}
function evidence(row,index){
  const uncertain=source!=='demo'||(Number.isFinite(row.confidence)&&row.confidence<.75);
  const stale=staleRow(row);
  const session=sessions.find(s=>s.id===row.sessionId);
  const pinned=pinnedExcerpt?.id===row.id&&pinnedExcerpt?.sessionId===row.sessionId;
  return '<article class="excerpt'+(pinned?' source-target':'')+'" tabindex="-1" aria-label="'+esc(voiceName(row)+' · '+replayClock(row.startedAt))+'" '+(archive?'id="e-'+row.anchor+'"':'')+'><div class="meta"><time dir="ltr">'+
    (whole||scale>2||cumulative?esc(displayDate(row.startedAt,{day:'numeric',month:'short',year:'2-digit'}))+' · ':'')+clock(row.startedAt)+':'+two(new Date(row.startedAt).getSeconds())+'</time>'+
    '<strong><bdi>'+esc(voiceName(row))+'</bdi></strong>'+
    (turns.valid(row)?'':row.attribution==='user_label'?'<span class="tag">'+t('כינוי ידני','User label')+'</span>':uncertain?'<span class="tag warn">'+t('שיוך משוער','Voice hypothesis')+'</span>':'')+
    (row.overlap?'<span class="tag warn">'+t('חפיפה','Overlap')+'</span>':'')+
    fallbackLabel(row)+
    (source==='device'&&session&&!recording()?tool('listen','play',t('האזנה למקור','Play source'),'tiny','data-index="'+index+'"'):'')+'</div>'+
    (pinned&&finder?.returnable()?button('returnFind',icon('search')+t('חזרה לתוצאות החיפוש','Back to results'),'link'):'')+
    sourceLine(row)+
    (typeof row.originalText==='string'&&row.originalText!==row.text?
      '<details class="raw compare"><summary>'+t('השוואה לתמלול הראשוני','Compare original transcript')+'</summary>'+
        sourceLine({...row,text:row.originalText,verified:false,revision:0,speakerTurns:undefined})+'</details>':'')+
    (row.summary||row.kind?'<div class="synthesis" role="group" aria-label="'+t('פרשנות וסיווג','Interpretation and category')+'"><span>'+icon('layers')+
     (row.summary?t('סיכום נגזר','Derived summary'):row.classification==='human'?t('סיווג ידני','User category'):t('סיווג מוצע','Suggested category'))+
     ' · '+(row.kind==='action'&&row.decision!=='accepted'?t('משימה מוצעת','Proposed action'):esc(kinds()[row.kind]||kinds().note))+
     (Number.isFinite(row.relevance)?' · '+t('רלוונטיות','Relevance')+' '+Math.round(row.relevance*100)+'%':'')+'</span>'+
     (row.summary?'<p dir="auto">'+esc(row.summary)+'</p>':'')+
     (stale?'<small class="notice">'+t('התמליל השתנה. הסיווג מתייחס לגרסה קודמת.','Transcript changed. Classification is based on an earlier version.')+'</small>':'')+'</div>':'')+
    '<div class="tags">'+(row.project?button('project',esc(row.project),'tag gold','data-value="'+esc(row.project)+'"'):'')+
    row.topics.slice(0,5).map(p=>button('branch',esc(p.join(' / ')),'tag',attrPath(p))).join('')+
    button('inspect',t('פרטי מקור','Source details'),'link','data-index="'+index+'" aria-label="'+
      esc(t('פרטי מקור','Source details')+' · '+voiceName(row)+' · '+replayClock(row.startedAt))+'"')+'</div>'+reviewButtons(row,index)+'</article>';
}
function readings(){
  const title=page==='map'?t('קטעי מקור','Source excerpts'):t('לפי סדר השיחה','Conversation order');
  const reverse=liveFollow||replay||newestFirst;
  const count=Math.min(displayEnd-displayStart,showAll?Infinity:6);
  const visible=Array.from({length:count},(_,i)=>reverse?displayEnd-1-i:displayStart+i);
  const limited=source==='device'&&(offset||more);
  return (replay?.history?'':timeline())+'<div class="row reading-head"><h2>'+title+' <bdi>'+matchedCount+'</bdi></h2>'+
    '<div class="actions">'+(!liveFollow&&!replay?button('sort',(reverse?'↓ ':'↑ ')+(reverse?t('אחרונים','Newest'):t('ראשונים','Oldest')),'link',flag(reverse)):'')+
    tool('search','search',t('חיפוש','Search'))+'</div></div>'+filters()+
    (source==='file'?pagination():limited?'<p class="notice">'+(replay?.history?
      t('ציר הנושאים והמסננים כוללים את כל הקטעים עד לרגע הנבחר. התמליל מוצג בעמודים.','Topic history and filters cover all excerpts up to this point. The transcript is paged.'):
      assignments||page!=='map'?t('פס הזמן מציג את העמוד הנוכחי בלבד.','The timeline covers this page only.'):
      t('המפה ופס הזמן מציגים את העמוד הנוכחי בלבד.','The map and timeline cover this page only.'))+'</p>'+(page==='daily'?pagination():''):'')+
    (items.length?'<div class="excerpts">'+visible.map(i=>evidence(items[i],i)).join('')+'</div>'+
    (displayEnd-displayStart>6?button('showAll',showAll?t('צמצום','Collapse'):archive||limited?t('כל הקטעים בעמוד','Show full page'):t('הצגת כל הקטעים','Show all excerpts'),'soft expand'):''):
    (page==='map'?button('clear',t('איפוס מסננים','Clear filters'),'link expand'):emptyReadings()))+pagination();
}
function stopLabel(reason){
  const labels={completed:t('הסתיימה כרגיל','Completed'),process_loss:t('התהליך נעצר','Process interrupted'),
    low_storage:t('שטח אחסון נמוך','Low storage'),audio_route:t('שינוי בקלט השמע','Audio input interruption'),
    no_input:t('אין אות שמע','No audio input'),capture_error:t('שגיאת הקלטה','Capture error')};
  return labels[reason]||t('סיבה לא ידועה','Unknown stop reason');
}
function inputSignalPanel(info,playable){
  const positive=n=>Number.isSafeInteger(n)&&n>0;
  const portion=(n,total)=>Number.isSafeInteger(n)&&n>=0&&n<=total;
  if(!info||!positive(info.inputSamples)||!positive(info.sampleRate)||
    !portion(info.zeroPacketSamples,info.inputSamples)||!portion(info.longestZeroSamples,info.zeroPacketSamples))return '';
  const pct=(n,total)=>n>0&&n*1000<total?'&lt;0.1%':(n/total*100).toFixed(1)+'%';
  const line=(name,value)=>'<div><dt>'+name+'</dt><dd><bdi>'+value+'</bdi></dd></div>';
  const reported=positive(info.policyObservedSamples)&&info.policyObservedSamples<=info.inputSamples&&
    portion(info.policySilencedSamples,info.policyObservedSamples);
  const rates=Array.isArray(info.sourceRatesHz)?[...new Set(info.sourceRatesHz.filter(positive))].slice(0,6):[];
  const converted=Number.isSafeInteger(info.convertedSamples)&&info.convertedSamples>=0;
  const compare=info.checkpointOnly!==true&&positive(playable)&&Number.isSafeInteger(info.inputDurationMs)&&info.inputDurationMs>=0;
  const delta=compare?playable-info.inputDurationMs:0;
  const sec=info.longestZeroSamples/info.sampleRate;
  return '<details class="input-signal"><summary>'+t('אות מהמיקרופון','Microphone input')+'</summary><dl>'+
    (compare?line(t('זמן קלט שהתקבל','Accepted input time'),withMs(info.inputDurationMs))+
      line(t('משך שמע לנגינה','Playable AAC duration'),withMs(playable))+
      line(t('הפרש בנגינה מול הקלט','Playback minus input'),
        (delta>0?'+':'')+(delta/1000).toFixed(3)+' s'):'')+
    line(t('דגימות במנות שכולן אפס','Samples in all-zero packets'),pct(info.zeroPacketSamples,info.inputSamples))+
    line(t('רצף האפסים הארוך ביותר','Longest zero run'),(sec>0&&sec<.01?'&lt;0.01':sec.toFixed(2))+' s')+
    line(t('השתקה לפי Android, מתוך הדגימות שנצפו','Android silencing among observed samples'),
      reported?pct(info.policySilencedSamples,info.policyObservedSamples):t('לא נמדד','Unavailable'))+
    (positive(info.runs)?line(t('רצפי הקלטה','Capture runs'),info.runs):'')+
    (rates.length?line(t('קצבי הפלט של AudioRecord','AudioRecord output rates'),rates.map(r=>r/1000).join(' · ')+' kHz'):'')+
    (converted?line(t('דגימות שהומרו ל־24 kHz','Samples converted to 24 kHz'),info.convertedSamples):'')+'</dl>'+
    '<small>'+(info.checkpointOnly?t('הנתונים עד נקודת השמירה האחרונה בלבד. ','Data through the last checkpoint only. '):'')+
    (compare?t('זמן הקלט אינו כולל השהיות או ריפוד של המקודד. הפעלה מחדש של המקודד יכולה לשנות את משך השמע לנגינה. ',
      'Input time excludes pauses and codec padding. Encoder restarts can change the playable duration. '):'')+
    t('שקט דיגיטלי עשוי להיות מכוון. המדידה מתייחסת לקלט שהתקבל במכשיר.','Digital silence may be intentional. These measurements describe the received microphone input.')+
    (rates.length?' '+t('הקצבים מדווחים על ידי Android. קצב החומרה בפועל אינו ידוע.', 'Android reports these rates. The physical hardware rate is unknown.'):'')+'</small></details>';
}
function auditPanel(id){
  const report=audits.get(id);
  if(!report)return '';
  const labels={checking:t('בדיקת שמע שמור…','Checking saved audio…'),
    verified:t('שלמות השמע השמור אומתה','Saved audio integrity verified'),
    structure_only:t('מבנה השמע נבדק בלבד','Audio structure checked only'),
    partial:t('בדיקה חלקית או שריד שהשתמר','Partial check or recovered fragment'),
    damaged:t('נמצאה אי־התאמה בבדיקת השמע','Audio integrity mismatch'),
    unavailable:t('הבדיקה אינה זמינה','Check unavailable')};
  const complete=!['checking','unavailable'].includes(report.state);
  const warnings=['partial','damaged','unavailable'].includes(report.state);
  const stats=[
    [t('מקטעים','Segments'),Number(report.segments||0)],
    [t('ערכי SHA-256 שנבדקו','SHA-256 digests checked'),Number(report.checkedDigests||0)],
    [t('משך שמע','Audio duration'),duration(report.durationMs)],
    [t('נפח','Size'),size(report.bytes||0)],
    [t('פערים ברצף','Continuity gaps'),'gaps'],
    [t('מקטעים פגומים','Damaged segments'),'corruptSegments'],
    [t('אי־התאמה לנתוני ההקלטה','Metadata mismatch'),'metadataMismatch'],
    [t('שברים שנשמרו','Preserved fragments'),'preservedFragments'],
    [t('חיבורי קלט מחדש או החלפות','Input changes or reconnections'),'routeChanges'],
    [t('התראות אות','Signal warnings'),'signalWarnings']
  ];
  const details=stats.map(([label,value],index)=>'<div><dt>'+label+'</dt><dd dir="ltr">'+
    (index<4?value:Number(report[value]||0))+'</dd></div>').join('');
  return '<section class="audit'+(warnings?' warning':'')+'" data-audit="'+esc(id)+'">'+
    '<div class="row" role="status">'+icon('shield')+'<strong>'+esc(labels[report.state]||labels.unavailable)+'</strong></div>'+
    (complete?'<details '+(warnings?'open':'')+'><summary>'+esc(stopLabel(report.stopReason))+'</summary>'+
      '<dl>'+details+'</dl></details>'+inputSignalPanel(report.inputSignal,report.durationMs)+'<small>'+
      t('הבדיקה חלה על קובצי השמע שנשמרו בלבד. היא אינה מאמתת את התמליל או את זהות הדוברים.','The check covers only the saved audio files. Transcript accuracy and speaker identity remain separate.')+'</small>':'')+'</section>';
}
function startAudit(id,explicit=false){
  if(!native||!id)return;
  const s=sessions.find(row=>row.id===id);
  if(!s||(!explicit&&(!(s.recovered||s.status==='interrupted')||audits.has(id)))||audits.get(id)?.state==='checking')return;
  audits.set(id,{state:'checking'});
  const result=call('auditRecording',{id},true);
  if(!result.ok)audits.set(id,{state:'unavailable'});
}
function retentionLabel(s){
  const origin=s.origin==='timeline'?s.importedAt:s.startedAt;
  if(!s.retentionDays||!Number.isFinite(origin))return '';
  return '<small>'+t('תאריך מחיקה משוער','Approximate deletion')+' · '+
    displayDate(origin+s.retentionDays*86400000)+'</small>';
}
function library(){
  const privateOnly=!native;
  const actions='<div class="actions">'+(catalogRevision?tool('refreshLibrary','reset',t('רענון מהאחסון','Refresh from storage')):'')+
    button('record',icon('mic')+t('הקלטה חדשה','New recording'),'primary')+'</div>';
  return heading(t('ארכיון','Library'),native?actions:'')+
    (finder?button('findArchive',icon('search')+'<span><strong>'+t('חיפוש בהקלטות','Search recordings')+'</strong><small>'+
      t('לפי יום, נושא או מילים מהשיחה','By day, topic or words from the conversation')+'</small></span>'+icon(english?'next':'back'),'find-launch'):'')+
    (restore?.panel()||'')+
    (privateOnly?'<div class="panel"><h2>'+t('תצוגה בדפדפן','Browser preview')+'</h2><p>'+t('הקלטה זמינה באפליקציית Android. אפשר לפתוח קובץ JSONL זמנית בדפדפן.','Recording is available in the Android app. Open a JSONL file temporarily in this browser.')+'</p>'+
      button('import',icon('download')+t('פתיחת JSONL','Open JSONL'),'primary')+'</div>':'')+
    (!sessions.length&&native?'<p class="empty">'+t('כאן יופיעו ההקלטות שיישמרו במכשיר.','Your on-device recordings will appear here.')+'</p>':'')+
    '<div id="session-list">'+sessions.map(sessionCard).join('')+'</div>'+
    '<div class="panel"><h2>'+t('מרחב הדגמה','Demo space')+'</h2><p>'+t('שיחה בדיונית נפרדת מהקלטות אישיות.','A fictional conversation kept apart from personal recordings.')+'</p>'+
    button('demo',t('פתיחת הדגמה','Open demo'),'soft')+'</div>';
}
function sessionCard(s){
  return '<article class="panel session" data-session="'+esc(s.id)+'"><div class="row"><div><h2>'+displayDate(s.startedAt)+' · <bdi>'+clock(s.startedAt)+'</bdi></h2>'+
      '<small dir="ltr">'+duration(s.durationMs)+' · '+size(s.bytes)+' · '+s.segments+' '+t('מקטעים','segments')+'</small>'+
      (s.bitrateKbps&&s.segmentSeconds?'<small><bdi>'+Number(s.bitrateKbps)+' kbps · '+Number(s.segmentSeconds)+' s</bdi>'+
        (s.quietCuts===true?' · '+t('העדפת הפסקות בדיבור','Quiet boundaries preferred'):'')+'</small>':'')+
      retentionLabel(s)+'</div>'+
      (s.recovered||s.status==='interrupted'?'<span class="tag warn">'+t('נקטעה','Interrupted')+'</span>':'')+'</div>'+
      (restore?.provenance(s)||'')+
      (s.stopReason&&s.stopReason!=='completed'?'<small>'+esc(stopLabel(s.stopReason))+'</small>':'')+
      (s.routeChanges||s.signalWarnings?'<small>'+t('שינויי קלט','Input changes')+' · '+Number(s.routeChanges||0)+' · '+t('התראות','Warnings')+' · '+Number(s.signalWarnings||0)+'</small>':'')+
      (s.id===state.id?button('record',t('חזרה להקלטה','Open recorder'),'primary'):'<div class="actions">'+
      button('recap',icon('layers')+t('סקירה','Recap'),'soft','data-id="'+esc(s.id)+'"')+
      button('play',icon('play')+t('האזנה','Listen'),'soft','data-id="'+esc(s.id)+'"')+
      button('sessionTranscript',icon('transcript')+t('תמליל','Transcript'),'soft','data-id="'+esc(s.id)+'"')+
      button('sessionTools',icon('prefs')+t('ניהול','Manage'),'soft','data-id="'+esc(s.id)+'"')+'</div>')+'</article>';
}
function captureSettings(){
  const segment=state.segmentSeconds||30,bitrate=state.bitrateKbps||48;
  const quiet=typeof state.quietCuts!=='boolean'?'':'<strong id="quiet-label">'+t('חלוקה בהפסקות בדיבור','Prefer quiet boundaries')+'</strong>'+
    '<div class="actions" role="group" aria-labelledby="quiet-label">'+[false,true].map(on=>
      button('quietCuts',on?t('מופעל','On'):t('כבוי','Off'),'soft'+active(state.quietCuts===on),
        'data-value="'+on+'" '+flag(state.quietCuts===on))).join('')+'</div>'+
    '<small>'+t('כדי להימנע מחלוקה באמצע הדיבור, מקטע עשוי להסתיים בשקט עד כ־2.5 שניות לפני הזמן המרבי. כל השמע נשמר.',
      'To avoid splitting speech, a segment can end during a quiet moment up to about 2.5 seconds before the maximum. All audio is kept.')+'</small>';
  const group=(field,values,current,unit)=>'<div class="actions">'+values.map(n=>
    button(field,'<bdi>'+n+' '+unit+'</bdi>','soft'+active(n===current),'data-value="'+n+'" '+flag(n===current))).join('')+'</div>';
  return '<section class="panel capture-options"><h2>'+icon('waveform')+t('איכות וקצב העיבוד','Quality and processing')+'</h2>'+
    '<p>'+t('חל על הקלטות חדשות בלבד. שמע בקצב נתונים גבוה יותר תופס יותר מקום.','Changes apply only to new recordings. Higher audio bitrates use more space.')+'</p>'+
    '<strong>'+t('קצב נתונים','Audio bitrate')+'</strong>'+group('bitrateKbps',[32,48,64],bitrate,'kbps')+
    '<small>'+t('נפח שמע משוער לשעה','Estimated audio per hour')+' · <bdi>~'+Math.ceil(bitrate*.45)+' MB</bdi></small>'+
    '<strong>'+t('אורך מקטע','Segment length')+'</strong>'+group('segmentSeconds',[10,15,30],segment,'s')+
    '<small>'+t('מקטעים קצרים זמינים לעיבוד מוקדם יותר ועשויים להגדיל את עומס המעבד.','Shorter segments become available sooner and can increase CPU use.')+'</small>'+quiet+'</section>';
}
function settings(){
  const values=[0,1,7,30,90];
  return heading(t('הגדרות','Settings'))+
    '<section class="panel"><h2>'+icon('shield')+t('שמירת הקלטות','Audio retention')+'</h2>'+
    '<p>'+t('השינוי חל רק על הקלטות חדשות. הזמן נספר מתחילת ההקלטה. מחיקה אוטומטית חלה על שמע ותמליל במכשיר ועשויה להתעכב עד לפתיחת האפליקציה. עותקים שייצאת נשארים בנפרד.','Changes apply only to new recordings, timed from the start. Audio and transcripts expire together on the device. Cleanup may wait until the app next opens. Exported copies remain separate.')+'</p>'+
    (native?'<div class="actions">'+values.map(n=>button('retention',n?n+' '+t('ימים','days'):t('ללא הגבלה','Keep until deleted'),'soft'+active(n===state.retentionDays),'data-value="'+n+'" '+flag(n===state.retentionDays))).join('')+'</div><p>'+size(state.freeBytes||0)+' '+t('פנויים במכשיר','free on device')+'</p>':
      '<small>'+t('זמין באפליקציית Android','Available in the Android app')+'</small>')+'</section>'+
    '<section class="panel"><h2>'+icon('waveform')+t('תמלול במכשיר','On-device speech engine')+'</h2><p>'+t('הורדת המודלים דורשת חיבור לרשת. עיבוד ההקלטות מתבצע במכשיר.','The models require a network download. Speech processing runs on the device.')+'</p>'+
    (native?enginePanel():'<small>'+t('זמין באפליקציית Android','Available in the Android app')+'</small>')+'</section>'+
    (native&&state.bitrateKbps!==undefined&&state.segmentSeconds!==undefined?captureSettings():'')+
    (native?backupPanel():'')+
    '<section class="panel"><h2>'+t('שפה ומקור מידע','Language and data')+'</h2><div class="actions">'+button('language',english?'עברית':'English','soft')+
    button('source',t('בחירת מקור','Choose source'),'soft')+'</div></section>';
}
function enginePanel(){
  const names={absent:t('טרם הותקן','Not installed'),loading:t('בהכנה','Preparing'),ready:t('מוכן','Ready'),error:t('שגיאה','Error')};
  return '<div id="engine"><p role="status">'+esc(names[engine.state]||engine.state)+' · '+(engine.pending||0)+' '+t('בהמתנה','queued')+
    (engine.message?' · '+esc(engine.message):'')+'</p><div class="actions">'+
    (engine.state==='absent'||engine.state==='error'?button('install',t('הורדה למכשיר','Download to phone'),'soft'):'')+
    (engine.state==='ready'||engine.state==='error'?button('remove',t('הסרת המודלים','Remove models'),'soft danger'):'')+'</div>'+
    (state.analysisWaitingForResume===true?'<p class="hebrew-warning">'+waitingForAnalysis()+'</p>':'')+
    hebrewPanel(names)+reviewEnginePanel(names)+'</div>';
}
const supportsHebrew=e=>['absent','loading','ready','error'].includes(e.hebrewState);
const hebrewSignature=e=>[e.state,e.hebrewState,e.hebrewEnabled===true].join('/');
function hebrewWarning(){
  return '<p class="hebrew-warning">'+t('במצב עברית בלבד אין זיהוי שפה אוטומטי. דיבור בשפות אחרות, כולל אנגלית וערבית, עלול להשתבש בתמלול. זמני המילים משוערים.',
    'Hebrew-only mode has no automatic language detection. Other languages, including English and Arabic, may be mistranscribed. Word times are estimates.')+'</p>';
}
function hebrewScope(){
  return '<p>'+t('הבחירה תחול על כל מקטע שיעובד מעכשיו, כולל מקטעים שבתור. תמלילים קיימים יישארו כפי שהם.',
    'The choice applies to all newly processed segments, including those in the queue. Existing transcripts stay unchanged.')+'</p>';
}
function hebrewPanel(names){
  if(!supportsHebrew(engine))return '';
  const state=engine.hebrewState,ready=engine.state==='ready',enabled=hebrewActive();
  const canInstall=state==='absent'||state==='error';
  const mode=(on,label)=>button('chooseHebrew',label,'soft'+active(enabled===on),
    'data-value="'+on+'" '+flag(enabled===on)+(enabled===on?' disabled':''));
  const modes=ready&&state==='ready'?'<div class="recognizer" role="group" aria-label="'+t('מנוע תמלול פעיל','Active recognizer')+'">'+
    mode(false,t('רב־לשוני','Multilingual'))+mode(true,t('עברית בלבד','Hebrew only'))+'</div>':'';
  const current=!ready?t('תחילה יש להתקין את מנוע התמלול.','Install the speech engine first.'):
    enabled?t('תמלול בעברית בלבד פעיל','Hebrew only is active'):t('תמלול רב־לשוני פעיל','Multilingual Whisper is active');
  return '<section id="hebrew-engine" aria-labelledby="hebrew-heading"><h3 id="hebrew-heading">'+
    t('תמלול בעברית','Hebrew recognition')+'</h3><p role="status">'+esc(names[state])+' · '+current+'</p>'+modes+
    (state==='loading'?'<p>'+t('בסיום ההורדה יופעל מצב עברית בלבד.','Hebrew-only mode will activate when ready.')+'</p>':'')+
    hebrewWarning()+'<div class="actions">'+(ready&&canInstall?
      button('offerHebrew',t('הורדת עברית','Download Hebrew')+' · <bdi dir="ltr">72.32 MB</bdi>','soft'):'')+
    (state==='absent'?'':button('stopHebrew',state==='loading'?t('ביטול והסרה','Cancel and remove'):
      t('הסרת חבילת העברית','Remove Hebrew pack'),'soft danger'))+'</div></section>';
}
function hebrewDialog(action,value){
  if(!native||!supportsHebrew(engine))return;
  const install=action==='offerHebrew',remove=action==='stopHebrew',enable=value==='true';
  const state=engine.hebrewState;
  if(remove?state==='absent':engine.state!=='ready'||(install?!['absent','error'].includes(state):
    state!=='ready'||enable===hebrewActive()))return;
  const method=install?'installHebrew':remove?'removeHebrew':'selectHebrew';
  const model='<p><bdi dir="ltr">Zipformer2 66M · Yakov Kolani · ivrit.ai · CC BY 4.0</bdi></p>';
  const details=install?model+'<p>'+t('הורדה של <bdi dir="ltr">72.32 MB</bdi> מ־<bdi dir="ltr">Hugging Face</bdi>. בסיום ההורדה יופעל תמלול בעברית בלבד במכשיר.',
    'Download 72.32 MB from Hugging Face. Hebrew-only recognition will activate on this device when ready.')+'</p>':
    remove?'<p>'+t('הורדה פעילה תבוטל, קובצי העברית יוסרו והתמלול יחזור למצב רב־לשוני.',
      'This cancels any active Hebrew download and removes the files. Recognition returns to multilingual Whisper.')+'</p>':
    enable?model:'<p>'+t('חבילת העברית תישאר במכשיר. ניתן לחזור אליה ללא הורדה נוספת.',
      'The Hebrew pack stays on the phone. You can switch back without downloading again.')+'</p>';
  const title=install?t('התקנת תמלול בעברית','Install Hebrew recognition'):remove?t('הסרת חבילת העברית','Remove Hebrew pack'):
    enable?t('מעבר לעברית בלבד','Switch to Hebrew only'):t('מעבר לתמלול רב־לשוני','Switch to multilingual Whisper');
  const confirm=install?t('הורדה והפעלה','Download and activate'):remove?t('הסרה','Remove'):t('אישור מעבר','Confirm switch');
  popup('recognizer-'+method,title,details+hebrewScope()+((install||enable)&&!remove?hebrewWarning():'')+
    '<div class="actions">'+button(method,confirm,remove?'danger solid':'primary',
      'data-value="'+enable+'" data-signature="'+esc(hebrewSignature(engine))+'"')+button('close',t('ביטול','Cancel'),'soft')+'</div>');
}
function reviewDescription(){
  return '<p><bdi dir="ltr">NVIDIA Nemotron-3-Diarization Q8</bdi><br>'+
    t('הורדה של כ־<bdi dir="ltr">107 MB</bdi> מ־<bdi dir="ltr">Hugging Face</bdi>.','Download about 107 MB from Hugging Face.')+'</p>'+
    '<p>'+t('בדיקה ניסיונית של חלוקת הדיבור בין קולות במקטעים חדשים, במכשיר בלבד. היא אינה מוכיחה זהות. העיבוד הנוסף עלול לצרוך יותר זיכרון, לחמם את המכשיר ולעכב את התמלול. במקרה של כשל יתבצע ניתוח רגיל.',
      'Experimental speaker review runs locally on new segments. It cannot prove identity. It may use more memory, increase heat and delay transcription. Standard analysis takes over if review fails.')+'</p>';
}
function reviewEnginePanel(names){
  if(engine.reviewAvailable!==true)return '';
  const state=engine.reviewState||'absent',mainReady=engine.state==='ready';
  const canInstall=state==='absent'||state==='error';
  return '<section id="review-engine" aria-labelledby="review-heading"><h3 id="review-heading">'+
    t('בדיקת קולות נוספת','Additional speaker review')+'</h3>'+reviewDescription()+
    '<p role="status">'+esc(names[state]||names.error)+
    (engine.reviewFallback===true?'<span class="review-fallback"> · '+t('הבדיקה כשלה. נעשה שימוש בניתוח הרגיל.','Review failed. Standard analysis was used.')+'</span>':'')+
    (!mainReady&&canInstall?' · '+t('תחילה יש להתקין את מנוע התמלול.','Install the speech engine first.'):'')+'</p>'+
    '<div class="actions">'+(mainReady&&canInstall?button('offerReview',t('התקנת בדיקת קולות','Install speaker review'),'soft'):'')+
    (state==='absent'?'':button('stopReview',state==='loading'?t('ביטול והסרה','Cancel and remove'):
      t('הסרת בדיקת הקולות','Remove speaker review'),'soft danger'))+'</div></section>';
}
function reviewEngineAction(install){
  if(!native||engine.reviewAvailable!==true)return;
  if(install&&engine.state!=='ready')return;
  popup(install?'review-consent':'review-removal',install?t('הוספת בדיקת קולות','Add speaker review'):t('הסרת בדיקת הקולות','Remove speaker review'),
    (install?reviewDescription():'<p>'+t('כל הורדה פעילה של החבילה תבוטל וקובצי הבדיקה הנוספת יוסרו.','Any active speaker review download will be cancelled and the review files removed.')+'</p>')+
    '<div class="actions">'+(install?button('installReview',t('אישור והורדה','Confirm download'),'primary'):
      button('removeReview',t('הסרה','Remove'),'danger solid'))+button('close',t('ביטול','Cancel'),'soft')+'</div>');
}
function backupStatus(){
  const result=call('backupStatus',{},true);
  return result.ok&&['off','choosing','copying','ready','unavailable','permission_lost'].includes(result.state)?result:null;
}
function backupPanel(){
  const info=backupStatus();
  if(!info)return '';
  const labels={
    off:t('כבוי','Off'),choosing:t('ממתין לבחירת תיקייה','Waiting for a folder'),
    copying:t('מעתיק ובודק','Copying and checking'),ready:t('מופעל','On'),
    unavailable:t('לא ניתן להשלים את הגיבוי','Backup unavailable'),permission_lost:t('אין גישה לתיקייה','Folder permission lost')
  };
  const enabled=!['off','choosing'].includes(info.state);
  const known=Number.isSafeInteger(info.pendingBytes)&&info.pendingBytes>=0&&info.pendingUnknown===0&&info.pending>0;
  const summary=enabled?'<p>'+t('מקטעים שאומתו','Verified segments')+' · <bdi>'+Number(info.verified||0)+' ('+size(info.verifiedBytes||0)+')</bdi><br>'+
    t('ממתינים','Pending')+' · '+Number(info.pending||0)+' · '+t('דולגו','Skipped')+' · '+Number(info.skipped||0)+'</p>'+
    (Number.isSafeInteger(info.completedSessions)&&info.completedSessions>=0?
      '<small>'+t('רשומות סיום שאומתו','Verified end receipts')+' · '+info.completedSessions+'</small>':'')+
    (Number.isSafeInteger(info.pendingCompletions)&&info.pendingCompletions>=0?
      '<small>'+t('הקלטות בהמתנה לבדיקה סופית','Recordings awaiting final checks')+' · '+info.pendingCompletions+'</small>':'')+
    (known?'<small>'+t('שמע AAC בתור','Queued AAC audio')+' · <bdi>'+size(info.pendingBytes)+'</bdi> · '+
      t('ייתכן שיידרש נפח נוסף אצל הספק.','Provider storage may require additional space.')+'</small>':'')+
    (info.lastVerifiedAt>0?'<small>'+t('אימות אחרון','Last verified')+' · '+displayDate(info.lastVerifiedAt)+' · <bdi>'+clock(info.lastVerifiedAt)+'</bdi></small>':'')+
    '<small>'+(info.includeExisting?t('כולל הקלטות קודמות','Includes earlier recordings'):t('הקלטה פעילה והקלטות עתידיות בלבד','Active and future recordings only'))+'</small>':'';
  return '<section class="panel" id="backup"><h2>'+icon('shield')+t('גיבוי שמע לתיקייה','Folder backup')+'</h2>'+
    '<p role="status">'+labels[info.state]+'</p>'+summary+
    (info.state==='unavailable'&&info.reason==='capture_space'?'<p class="notice">'+
      t('העתקת הגיבויים מושהית כדי להשאיר מקום להקלטה. אפשר לנסות שוב כשיתפנה מקום.',
        'Backup copies are paused to preserve recording space. Retry when more space is available.')+'</p>':'')+
    '<p>'+t('הספק שתבחרו עשוי לסנכרן את השמע לענן. מחיקה מקומית וכיבוי הגיבוי משאירים עותקים בתיקייה.','Your folder provider may sync audio to the cloud. Local deletion and disabling backup leave existing copies in the folder.')+'</p>'+
    (enabled?'<small>'+t('כדי לבחור תיקייה אחרת יש לכבות את הגיבוי ולהגדירו שוב.','To select a new folder, disable backup and set it up again.')+'</small>':'')+
    '<div class="actions">'+(info.state==='off'?button('backupConsent',t('הגדרת גיבוי','Set up backup'),'soft'):'')+
    (info.state==='unavailable'?button('retryBackup',t('ניסיון נוסף','Retry'),'soft'):'')+
    (enabled?button('stopBackup',t('כיבוי גיבוי','Disable backup'),'soft danger'):'')+'</div></section>';
}
function refreshBackup(){
  const section=$('#backup');
  if(native&&section)section.outerHTML=backupPanel();
}
function backupConsent(){
  popup('backup-consent',t('גיבוי שמע מחוץ לאפליקציה','Back up audio outside the app'),
    '<p>'+t('רק מקטעי שמע סגורים שאומתו בעזרת SHA-256 יועתקו לתיקייה. הספק שתבחרו עשוי לסנכרן אותם מחוץ למכשיר.','Only sealed audio segments verified by SHA-256 are copied. Your selected provider may sync audio off this device.')+'</p>'+
    '<p>'+t('העותקים נשארים אחרי מחיקה מקומית, תום תקופת השמירה או כיבוי הגיבוי. אין לאפליקציה דרך למחוק אותם.','Copies remain after local deletion, retention expiry or disabling backup. The app cannot remove them.')+'</p>'+
    '<small>'+t('כברירת מחדל הגיבוי כולל הקלטה פעילה והקלטות עתידיות.','By default this includes the active recording and future recordings.')+'</small>'+
    '<label class="check"><input type="checkbox" id="backup-existing">'+t('לכלול גם הקלטות קודמות','Include earlier recordings')+'</label>'+
    '<div class="actions">'+button('chooseBackup',t('יש הסכמה, בחירת תיקייה','Agree and select folder'),'primary')+
    button('close',t('ביטול','Cancel'),'soft')+'</div>');
}
function stopLocalAudio(){
  returnWord=null;
  clipRequest?.abort();clipRequest=null;
  if(playingUrl){
    modal.querySelector('audio')?.pause();
    URL.revokeObjectURL(playingUrl);playingUrl=null;
  }
}
function close(){
  stopReviewAudio(true);
  clearRecap();
  finder?.dismiss();
  names?.dismiss();
  if(dialogMode==='player'&&native)call('pausePlayback',{},true);
  stopLocalAudio();
  dialogMode='';if(modal.open)modal.close();else modal.removeAttribute('open');
  reviewRow=null;collectTurns=null;modal.replaceChildren();
  if(deferredData&&!drag)render();
}
function popup(mode,title,html){
  stopReviewAudio(true);
  clearRecap();
  if(mode!=='archive-search')finder?.dismiss();
  if(!mode.startsWith('name-'))names?.dismiss();
  stopLocalAudio();
  if(dialogMode==='player'&&mode!=='player')call('pausePlayback',{},true);
  dialogMode=mode;
  modal.innerHTML='<div class="row dialog-head"><h2 id="dialog-title">'+title+'</h2>'+tool('close','close',t('סגירה','Close'))+'</div>'+html;
  modal.setAttribute('aria-labelledby','dialog-title');
  if(!modal.open){if(modal.showModal)modal.showModal();else modal.setAttribute('open','')}
  modal.scrollTop=0;
}
function ask(title,message,yes,action,warning=false){
  popup('confirm',title,'<p>'+message+'</p><div class="actions">'+button(action,yes,warning?'danger solid':'primary')+button('close',t('ביטול','Cancel'),'soft')+'</div>');
}
function picker(){
  const at=replay?.at??focus,d=new Date(at);
  const date=d.getFullYear()+'-'+two(d.getMonth()+1)+'-'+two(d.getDate());
  const selected=whole?2:scale;
  const options=scaleNames().map((name,i)=>'<option value="'+i+'" '+(selected===i?'selected':'')+'>'+
    (i?name:t('דקה','Minute'))+'</option>').join('');
  popup('calendar',t('בחירת זמן','Choose a time'),'<form id="picker"><label>'+t('תאריך','Date')+
    '<input required id="date" type="date" dir="ltr" min="1970-01-01" max="2099-12-31" value="'+date+'"></label>'+
    (page==='daily'?'':'<label>'+t('שעה מקומית','Local time')+'<input id="time" required type="time" dir="ltr" value="'+clock(at)+'"></label>'+
    '<label>'+t('טווח להצגה','Show period')+'<select id="picker-scale">'+options+'</select></label>'+
    '<small>'+t('שינוי השעה בוחר תצוגת דקה. אפשר להרחיב את הטווח.','Changing the time selects a minute. Choose a wider period if needed.')+'</small>')+
    '<button class="primary">'+t('מעבר','Go')+'</button></form>');
  $('#time')?.addEventListener('input',()=>{$('#picker-scale').value='0'});
  $('#picker').dataset.instant=String(at);
}
function search(){
  if(finder&&page==='library'){finder.open();return}
  popup('search',archive?t('חיפוש בקובץ המקומי','Search local snapshot'):t('חיפוש בטווח הנוכחי','Search this period'),'<form id="search"><label>'+esc(frameName())+
    '<input id="search-input" type="search" maxlength="'+(source==='device'?200:256)+'" value="'+esc(query)+'" autocomplete="off" placeholder="'+t('מילים מתוך השיחה','Words from the conversation')+'"></label>'+
    (archive&&page!=='daily'?'<label class="check"><input id="all-time" type="checkbox" checked>'+t('חיפוש בכל התקופות','Search all dates')+'</label>':'')+
    '<button class="primary">'+t('חיפוש','Search')+'</button></form>'+
    (finder&&source==='device'?button('findArchive',icon('search')+t('חיפוש בכל ההקלטות','Search all recordings'),'link find-all'):''));
  $('#search-input').focus();
}
function filterPopup(){
  const names=new Map(allItems.map(i=>[voiceKey(i),voiceOption(i)]));
  const options=(list,current,labels)=>['',...new Set(list.filter(Boolean)),...(current&&!list.includes(current)?[current]:[])].map(o=>'<option value="'+esc(o)+'" '+(o===current?'selected':'')+'>'+esc(labels?.get(o)||o||t('הכול','Any'))+'</option>').join('');
  popup('filters',t('סינון הקטעים','Filter excerpts'),'<form id="filter"><label>'+t('קול בהקלטה','Voice in recording')+'<select id="speaker">'+options([...names.keys()],speaker,names)+'</select></label>'+
    '<label>'+t('פרויקט','Project')+'<select id="project">'+options(allItems.map(i=>i.project),project)+'</select></label>'+
    '<label>'+t('רלוונטיות מינימלית','Minimum relevance')+'<select id="relevance">'+[0,.3,.6,.9].map(n=>'<option value="'+n+'" '+(relevance===n?'selected':'')+'>'+(n?Math.round(n*100)+'%':t('ללא סינון','No minimum'))+'</option>').join('')+'</select></label>'+
    '<div class="actions"><button class="primary">'+t('החלה','Apply')+'</button>'+button('clear',t('איפוס','Clear'),'soft')+'</div></form>');
}
function sourcePicker(){
  if(archive){
    popup('source',t('עותק מקומי','Local snapshot'),'<p>'+archive.sessionCount+' '+t('הקלטות','recordings')+' · '+archive.rows.length+' '+t('קטעים','excerpts')+'</p>'+
      '<p>'+t('התוכן בקובץ זה פרטי ואינו מוצפן. החיפוש והתצוגה מקומיים, ללא שליחת נתונים.','This file contains unencrypted private content. Reading and search stay local.')+'</p>'+
      '<p>'+t('כל הזמנים מוצגים באזור הזמן של המכשיר. קישורי הקטעים תקפים לעותק הנוכחי בלבד.','Times use this device’s time zone. Excerpt links are specific to this copy.')+'</p>');return;
  }
  popup('source',t('מקור מידע','Data source'),'<p>'+t('תוכן ההדגמה בדוי. קטעי המקור מוצגים בנפרד מתובנות שנגזרו מהם.','Demo excerpts are fictional. Source lines are kept separate from derived summaries.')+'</p><div class="actions">'+
    (native?button('device',t('המכשיר שלי','My device'),'soft'+active(source==='device')):'')+
    button('demo',t('הדגמה','Demo'),'soft'+active(source==='demo'))+
    (!native?button('import',t('פתיחה לקריאה בלבד · JSONL','Read-only JSONL'),'soft'):'')+
    (imported.length?button('file',t('קובץ פתוח','Open file'),'soft')+button('forget',t('הסרת הקובץ מהתצוגה','Forget file'),'soft danger'):'')+'</div>');
}
function revisionHeader(row){
  return '<div class="row"><strong>'+(row.revision?t('גרסה','Revision')+' '+Number(row.revision):t('תמליל ראשוני','Original transcript'))+'</strong>'+decisionTag(row)+'</div>'+
    '<small>'+esc(voiceName(row))+(row.project?' · '+esc(row.project):'')+
    (Number.isFinite(row.reviewedAt)?' · '+displayDate(row.reviewedAt)+' '+clock(row.reviewedAt):'')+'</small>'+
    '<small class="history-topic">'+esc(kinds()[row.kind]||kinds().note)+' · '+row.topics.map(p=>esc(p.join(' / '))).join(' · ')+
    (Number.isFinite(row.relevance)?' · '+Math.round(row.relevance*100)+'%':'')+'</small>';
}
function historyDialog(row){
  if(!row||source==='file')return;
  const history=historyFor(row);
  if(!history.length){toast(t('לא נמצאו גרסאות','No versions available'));return}
  popup('history',t('גרסאות המקור','Transcript history'),
    '<p>'+t('כל שינוי נשמר כגרסה נפרדת. השמע המקורי נשאר ללא שינוי.','Each change is a separate version. The original audio is unchanged.')+'</p>'+
    history.map(item=>'<article class="revision">'+revisionHeader(item)+sourceLine(item)+'</article>').join(''));
}
function topicEditor(row){
  const n=Number.isFinite(row.relevance)?Math.round(row.relevance*100):null;
  return '<div class="topic-editor"><label>'+t('סוג','Category')+
    '<select id="review-kind">'+Object.entries(kinds()).map(([key,label])=>'<option value="'+key+'" '+(key===(row.kind||'note')?'selected':'')+'>'+label+'</option>').join('')+'</select></label>'+
    '<label>'+t('נושאים · מסלול בכל שורה','Topics · one path per line')+
    '<textarea id="review-topics" rows="3" dir="auto" maxlength="4000" spellcheck="false"></textarea></label>'+
    '<small>'+t('למשל עבודה / תכנון / אבני דרך. עד 8 מסלולים, 6 רמות בכל אחד.','Example Work / Planning / Milestones. Up to 8 paths with 6 levels each.')+'</small>'+
    '<label class="range"><span>'+t('רלוונטיות','Relevance')+'</span> <output id="relevance-label">'+(n==null?t('לא נקבעה','Unset'):n+'%')+'</output>'+
    '<input id="review-relevance" type="range" min="0" max="100" value="'+(n??50)+'" dir="ltr"></label>'+
    '<label class="check" id="recheck" '+(staleRow(row)?'':'hidden')+'><input type="checkbox" id="classified">'+
    t('בדקתי מחדש את הסיווג מול התמליל','I rechecked the category against the transcript')+'</label></div>';
}
// A review clip is an excerpt interval, never a word or alias estimate.
// The decoder enforces the limit even when the WebView is busy or suspended.
function attachReviewAudio(row){
  if(source!=='device'||state.clipPlayback!==true||recording()||!Number.isSafeInteger(row.offsetMs)||
     row.offsetMs<0||!Number.isSafeInteger(row.endAt)||!Number.isSafeInteger(row.startedAt))return;
  const session=sessions.find(s=>s.id===row.sessionId);
  const end=Math.min(session?.durationMs,row.offsetMs+row.endAt-row.startedAt);
  if(!Number.isSafeInteger(end)||end<=row.offsetMs)return;
  reviewMedia={id:row.sessionId,start:row.offsetMs,at:row.offsetMs,end,playing:false};
  $('#review').insertAdjacentHTML('afterbegin','<div id="review-audio" role="group" aria-label="'+t('האזנה לקטע','Excerpt playback')+'">'+
    button('reviewPlay','','soft','aria-pressed="false"')+
    '<div class="row" dir="ltr">'+(end-row.offsetMs>22000?tool('reviewPrev','back',t('הקטע הקודם','Previous clip')):'')+
    '<bdi></bdi>'+(end-row.offsetMs>22000?tool('reviewNext','next',t('הקטע הבא','Next clip')):'')+'</div></div>');
  paintReviewAudio();
}
function paintReviewAudio(){
  if(!reviewMedia||!$('#review-audio'))return;
  const {playing,at,start,end}=reviewMedia;
  const play=$('#review-audio [data-act=reviewPlay]');
  play.innerHTML=playing?icon('stop')+t('עצירת השמע','Stop audio'):icon('play')+t('האזנה לקטע','Listen to clip');
  play.setAttribute('aria-pressed',String(playing));
  $('#review-audio bdi').textContent=withMs(at)+' – '+withMs(Math.min(at+22000,end));
  if(end-start>22000){
    $('#review-audio [data-act=reviewPrev]').disabled=at<=start;
    $('#review-audio [data-act=reviewNext]').disabled=at+22000>=end;
  }
}
function stopReviewAudio(detach=false){
  if(!reviewMedia)return;
  const wasPlaying=reviewMedia.playing;
  reviewMedia.playing=false;
  if(detach){reviewMedia=null;$('#review-audio')?.remove()}
  else paintReviewAudio();
  if(wasPlaying)call('pausePlayback',{},true);
}
function reviewAudio(action){
  if(!reviewMedia||dialogMode!=='review'||!reviewRow||document.hidden||recording())return;
  const c=reviewMedia;
  if(action!=='reviewPlay'){
    if(c.playing)stopReviewAudio();
    const next=c.at+(action==='reviewPrev'?-22000:22000);
    if(next>=c.start&&next<c.end)c.at=next;
    paintReviewAudio();return;
  }
  if(c.playing){stopReviewAudio();return}
  const {sessionId,id,startedAt,offsetMs,revision=0}=reviewRow;
  const check=call('archiveSearch',{mode:'resolve',sessionId,id,startedAt,offsetMs,revision},true);
  if(!check.ok||check.valid!==true){
    toast(t('הקטע השתנה או הוסר. פתחו אותו שוב.','Excerpt changed or unavailable. Reopen it to listen.'));return;
  }
  c.playing=call('play',{id:c.id,offsetMs:c.at,endMs:Math.min(c.at+22000,c.end)}).ok===true;
  paintReviewAudio();
}
function reviewDialog(row){
  if(!row||source==='file')return;
  const history=historyFor(row);
  if(!history.length){toast(t('לא נמצאו גרסאות','No versions available'));return}
  reviewRow=history.at(-1);
  const current=reviewRow;
  popup('review',t('בדיקת קטע','Review excerpt'),
    summaryBlock(current)+'<small>'+t('שינויים נשמרים בגרסה חדשה.','Changes create a new revision.')+
    (source==='demo'?' '+t('בדוגמה זו השינויים זמניים.','Demo changes are temporary.'):'')+'</small>'+
    '<details class="raw"><summary>'+t('הצגת התמלול הראשוני','View original transcript')+'</summary>'+sourceLine(history[0])+'</details>'+
    '<form id="review"><label>'+t('תמליל מילולי, ללא סיכום','Verbatim transcript, without summary')+
    '<textarea rows="4" maxlength="8192" id="review-text" dir="auto"></textarea></label>'+
    '<label class="check"><input type="checkbox" id="verified" '+(current.verified===true?'checked':'')+'>'+
    t('בדקתי מול ההקלטה שהתמליל מדויק','I checked this transcript against the recording')+'</label>'+
    '<label>'+t('כינוי לדובר בקטע זה בלבד','Speaker alias for this excerpt only')+
      '<input id="review-speaker" dir="auto" maxlength="100" autocomplete="off" value="'+esc(current.speaker)+'"></label>'+
    '<section id="turn-editor"></section>'+
    '<label>'+t('פרויקט','Project')+
      '<input id="review-project" dir="auto" maxlength="100" autocomplete="off" value="'+esc(current.project)+'"></label>'+
    topicEditor(current)+
    '<label>'+t('בדיקת ההצעה · ללא ביצוע פעולה','Review proposal · no action is executed')+
    '<select id="review-decision"><option value="pending">'+t('טרם נבדקה','Pending')+'</option>'+
      '<option value="accepted" '+(current.decision==='accepted'?'selected':'')+'>'+t('אישור','Accept')+'</option>'+
      '<option value="rejected" '+(current.decision==='rejected'?'selected':'')+'>'+t('דחייה','Reject')+'</option></select></label>'+
    '<div class="actions"><button class="primary">'+t('שמירת גרסה','Save revision')+'</button>'+button('close',t('ביטול','Cancel'),'soft')+'</div></form>');
  $('#review-text').value=current.text;
  $('#review-topics').value=current.topics.map(p=>p.join(' / ')).join('\n');
  const markPending=()=>{$('#review-decision').value='pending'};
  $('#review-text').addEventListener('input',()=>{
    $('#verified').checked=false;$('#review-text').dataset.dirty='true';
    $('#recheck').hidden=false;$('#classified').checked=false;markPending();
  });
  $('#review-kind').addEventListener('change',markPending);
  $('#review-topics').addEventListener('input',()=>{$('#review-topics').dataset.dirty='true';markPending()});
  $('#review-relevance').addEventListener('input',e=>{
    e.target.dataset.dirty='true';$('#relevance-label').textContent=e.target.value+'%';markPending();
  });
  collectTurns=turns.editor($('#turn-editor'),current);
  attachReviewAudio(current);
}
function saveReview(){
  const row=reviewRow;
  if(!row||source==='file')return;
  const changes=collectTurns?collectTurns():{};
  if(!changes)return;
  const text=$('#review-text').dataset.dirty?$('#review-text').value:row.text;
  const alias=$('#review-speaker').value.trim();
  const projectName=$('#review-project').value.trim();
  const verified=$('#verified').checked,status=$('#review-decision').value;
  if(!text.trim()&&(verified||row.text.trim())){toast(t('התמליל ריק','The transcript is empty'));return}
  if(text!==row.text)changes.text=text;
  if(alias!==(row.speaker||''))changes.speaker=alias||'unknown';
  if(projectName!==(row.project||''))changes.project=projectName;
  if(verified!==!!row.verified||changes.text!==undefined)changes.verified=verified;
  if($('#review-topics').dataset.dirty){
    const paths=$('#review-topics').value.trim().split(/\r?\n/).filter(s=>s.trim()).map(p=>p.split(/\s+\/\s+/).map(s=>s.trim()));
    if(paths.length<1||paths.length>8||paths.some(p=>p.length>6||p.some(s=>!s||s.length>80))){
      toast(t('נדרשים 1–8 מסלולים, עד 6 רמות ו־80 תווים לשם.','Use 1–8 paths, up to 6 levels and 80 characters per label.'));return;
    }
    if(JSON.stringify(paths)!==JSON.stringify(row.topics))changes.topics=paths;
  }
  if($('#review-relevance').dataset.dirty)changes.relevance=Number($('#review-relevance').value)/100;
  const category=$('#review-kind').value;
  if(category!==(row.kind||'note')||$('#classified').checked)changes.kind=category;
  const reclassified=changes.kind!==undefined||changes.topics!==undefined||changes.relevance!==undefined;
  if((staleRow(row)||changes.text!==undefined)&&status==='accepted'&&!reclassified){
    toast(t('לפני האישור יש לבדוק שוב את הסיווג.','Recheck the classification before accepting.'));return;
  }
  if(status!==vote(row)||((changes.text!==undefined||reclassified)&&status!=='pending'))changes.decision=status;
  if(!Object.keys(changes).length){close();return}
  const revision=Number(row.revision)||0;
  if(source==='demo'){
    const prior=demoChanges.get(row.id)||[];
    const attrs={...(changes.text!==undefined?{decision:undefined,classification:'rules-v2:prior-text'}:{}),
      ...(reclassified?{classification:'human',decision:undefined}:{}),...(changes.speaker?{attribution:'user_label'}:{})};
    if(changes.speakerTurns){
      attrs.speaker='unknown';
      attrs.attribution=changes.speakerTurns.length?'user_turns':'insufficient';
      if(!changes.speakerTurns.length)changes.speakerTurns=undefined;
    }
    demoChanges.set(row.id,[...prior,{...attrs,...changes,reviewedAt:Date.now()}]);
  }else{
    const result=call('review',{id:row.id,sessionId:row.sessionId,baseRevision:revision,changes});
    if(!result.ok)return;
  }
  if(replay)replay.key='';
  reviewRow=null;close();render();toast(t('גרסה נשמרה','Revision saved'));
}
const withMs=ms=>duration(ms)+'.'+String(ms%1000).padStart(3,'0');
const wordLabel=key=>{
  const labels={
    assigned:t('שיוך משוער','Estimated assignment'),hypothesis:t('השערה','Hypothesis'),
    user_label:t('כינוי ידני','User label'),overlap:t('חפיפה','Overlap'),boundary:t('מעבר בין קולות','Speaker boundary'),
    insufficient:t('מעט מדי מידע','Insufficient evidence'),unconfirmed:t('שיוך לא מאושר','Unconfirmed'),
    agree:t('התאמה בין המודלים','Models agree'),disagree:t('מחלוקת בין המודלים','Models disagree'),
    primary_uncertain:t('המודל הראשון נמנע משיוך','Primary abstained'),
    secondary_uncertain:t('המודל השני נמנע משיוך','Secondary abstained')
  };
  return typeof key==='string'&&Object.prototype.hasOwnProperty.call(labels,key)?labels[key]:'';
};
function candidates(values){
  if(!Array.isArray(values))return '';
  const labels=values.filter(s=>typeof s==='string'&&s.trim()&&s!=='unknown').slice(0,128);
  if(!labels.length)return '';
  return '<small class="candidates">'+t('קולות אפשריים בלבד','Possible voices only')+' · '+
    labels.map(value=>'<bdi>'+esc(value)+'</bdi>').join(' · ')+'</small>';
}
const validWordTime=w=>Number.isSafeInteger(w.start_ms)&&Number.isSafeInteger(w.end_ms)&&w.start_ms>=0&&w.end_ms>w.start_ms;
const unresolvedWord=w=>!w||typeof w.speaker!=='string'||!w.speaker||w.speaker==='unknown'||
  !validWordTime(w)||w.review===true||(Number.isFinite(w.overlap_ms)&&w.overlap_ms>0)||
  ['insufficient','boundary','overlap','unconfirmed'].includes(w.attribution)||
  ['disagree','primary_uncertain','secondary_uncertain'].includes(w.cross_check);
function wordEstimate(row){
  return row.timing==='zipformer-emission-estimate-v1'?
    t('זמני המילים בעברית משוערים לפי מועד הפקת הטקסט במודל.','Hebrew word times are estimated from model token emissions.'):
    t('תזמון המילים משוער מתחילת השמע.','Word timing is estimated from the start of the audio.');
}
function wordSpan(row,w){
  if(row.timing==='window'||!validWordTime(w)||!Number.isSafeInteger(row.offsetMs)||!Number.isSafeInteger(row.endAt))return null;
  const start=row.offsetMs,end=start+row.endAt-row.startedAt;
  if(w.start_ms<start||w.end_ms>end)return null;
  const from=Math.max(start,w.start_ms-200);
  return {from,to:Math.min(end,w.end_ms+200,from+20000)};
}
function wordRows(row,index,page=0){
  const words=row.words,begin=page*32,end=Math.min(words.length,begin+32);
  let html='<ol class="word-list" start="'+(begin+1)+'">';
  for(let i=begin;i<end;i++){
    const w=words[i];
    if(!w||typeof w.text!=='string'){html+='<li>'+t('רשומה לא תקינה','Invalid record')+'</li>';continue}
    const uncertain=unresolvedWord(w);
    const canPlay=wordSpan(row,w)&&((archive?.media(row)&&Number.isFinite(row.partOffsetMs))||
      (source==='device'&&!recording()&&sessions.some(s=>s.id===row.sessionId)));
    const voice=typeof w.speaker==='string'?voiceName(w):voiceName({});
    const scores=Number.isFinite(w.probability)&&w.probability>=0&&w.probability<=1?'ASR '+Math.round(w.probability*100)+'%':'';
    const timing=validWordTime(w)?'<bdi>'+withMs(w.start_ms)+' – '+withMs(w.end_ms)+'</bdi>':t('תזמון חסר או לא תקין','Timing missing or invalid');
    html+='<li class="'+(uncertain?'uncertain':'')+'"><div class="word-top"><span class="token-text" dir="auto">'+esc(w.text)+'</span>'+
      '<bdi>'+esc(voice)+'</bdi>'+(canPlay?tool('wordClip','play',t('האזנה למילה בהקשר','Play with context'),'tiny','data-index="'+index+'" data-value="'+i+'"'):'')+'</div>'+
      '<small>'+timing+'</small><small class="word-status">'+
      [uncertain?t('לבדיקה','Review'):'',wordLabel(w.attribution),Number.isSafeInteger(w.overlap_ms)&&w.overlap_ms>0?w.overlap_ms+' ms '+t('בחפיפה','overlap'):'',scores].filter(Boolean).join(' · ')+'</small>'+
      candidates(w.candidates);
    if(w.cross_check||w.primary_speaker||w.secondary_speaker){
      html+='<small>'+wordLabel(w.cross_check)+'</small>';
      for(const key of ['primary','secondary']){
        const id=w[key+'_speaker'];
        if(typeof id!=='string')continue;
        html+='<small>'+(key==='primary'?t('ראשון','Primary'):t('שני','Secondary'))+' · <bdi>'+esc(voiceName({speaker:id}))+'</bdi> '+
          wordLabel(w[key+'_attribution'])+'</small>';
      }
    }
    html+='</li>';
  }
  const nav=(p,label,disabled)=>button('wordPage',label,'soft','data-index="'+index+'" data-value="'+p+'" '+(disabled?'disabled':''));
  return html+'</ol>'+(words.length>32?'<div class="paging">'+nav(page-1,t('הקודם','Previous'),page===0)+
    '<bdi>'+(begin+1)+'–'+end+' / '+words.length+'</bdi>'+nav(page+1,t('הבא','Next'),end===words.length)+'</div>':'');
}
function wordDetails(row,index){
  const words=row.words;
  if(row.timing==='window'||!Array.isArray(words)||!words.length)return '<small class="no-words">'+
    t('אין תזמון למילים בודדות. הזמנים מתייחסים לקטע כולו.','No word-level timing. Times refer to this excerpt as a whole.')+'</small>';
  const raw=row.originalText??row.text;
  const mismatch=words.some(w=>!w||typeof w.text!=='string')||words.map(w=>w.text).join('')!==raw;
  const needs=words.filter(unresolvedWord).length;
  return '<details class="word-details"><summary>'+t('תזמון ושיוך מילים','Word timing and attribution')+' · '+words.length+'</summary>'+
    '<small>'+t('הצעות למילים בתמלול הראשוני. ציון ASR מתייחס לזיהוי מילה בלבד.','Word hypotheses from the initial transcript. ASR scores refer only to word recognition.')+'</small>'+
    (needs?'<small class="notice">'+(needs===1?t('מילה אחת דורשת בדיקה','1 word needs review'):needs+' '+t('מילים דורשות בדיקה','words need review'))+'</small>':'')+
    (mismatch?'<small class="notice">'+t('המילים אינן משחזרות במדויק את הטקסט הראשוני. הטקסט נשמר בנפרד.','Aligned words differ from the original. The source text is kept separately.')+'</small>':'')+
    '<div id="word-page">'+wordRows(row,index)+'</div></details>';
}
function playWord(row,index){
  const span=wordSpan(row,row.words[index]);
  if(!span)return;
  if(source==='device'){
    player(row.sessionId,span.from,span.to);
  }else if(archive?.media(row)&&Number.isFinite(row.partOffsetMs))localAudio({...row,
    partOffsetMs:row.partOffsetMs+span.from-row.offsetMs,endAt:row.startedAt+span.to-span.from},true,index);
  if(dialogMode!=='player'&&dialogMode!=='local-audio')return;
  returnWord={row,index};
  const word=row.words[index];
  modal.querySelector('.dialog-head').insertAdjacentHTML('afterend','<div class="word-context">'+
    button('backToWord',t('חזרה למילה','Back to word'),'link')+
    '<small>'+t('הצעת תמלול','Transcript hypothesis')+' · <bdi>'+withMs(word.start_ms)+'</bdi></small>'+
    '<small class="word-estimate">'+wordEstimate(row)+'</small>'+
    '<div class="token-text" dir="auto">'+esc(word.text)+'</div></div>');
}
function resumeWord(){
  const {row,index}=returnWord,position=items.indexOf(row);
  if(position<0&&row!==replay?.citation?.row){close();return}
  evidenceDialog(row);
  $('.word-details').open=true;
  $('#word-page').innerHTML=wordRows(row,position,Math.floor(index/32));
  const entry=modal.querySelectorAll('.word-list li')[index%32];
  entry.classList.add('selected-word');
  entry.querySelector('button')?.focus({preventScroll:true});
  entry.scrollIntoView({block:'center'});
}
function excerptTime(start,end){
  const interval=Number.isSafeInteger(end)&&end>start;
  const precise=interval&&(start%1000!==0||end%1000!==0);
  const time=ms=>clock(ms)+':'+two(new Date(ms).getSeconds())+(precise?'.'+String(new Date(ms).getMilliseconds()).padStart(3,'0'):'');
  const first=displayDate(start),last=interval?displayDate(end):first;
  const range=interval?' – '+(last!==first?last+' · ':'')+time(end):'';
  return '<p class="excerpt-time">'+first+'<br><bdi dir="ltr">'+time(start)+range+'</bdi></p>';
}
function evidenceDialog(row){
  if(!row)return;
  const idx=items.indexOf(row);
  const extra=archive?.media(row)&&Number.isFinite(row.partOffsetMs)?'localAudio':
    source==='device'&&!recording()&&sessions.some(s=>s.id===row.sessionId)?'clip':'';
  popup('inspect',t('פרטי מקור','Source details'),sourceLine(row)+summaryBlock(row)+
    '<div class="actions source-actions">'+button('focusMinute',t('מעבר לדקה הזאת','Go to minute'),'soft','data-index="'+idx+'"')+
      (extra?button(extra,icon('play')+t('קטע שמע','Listen to clip'),'soft','data-index="'+idx+'" data-clip="true"'):'')+
      (archive?'<a href="#e-'+row.anchor+'" class="anchor" dir="ltr">#e-'+row.anchor+'</a>':'')+'</div>'+
    excerptTime(row.startedAt,row.endAt)+
    (row.timing!=='window'&&Array.isArray(row.words)&&row.words.length?'<small class="word-estimate">'+wordEstimate(row)+'</small>':'')+
    '<p><bdi>'+esc(voiceName(row))+'</bdi> '+(turns.valid(row)?turns.provenance(row,source==='file'):wordLabel(row.attribution))+(row.overlap&&row.attribution!=='overlap'?' · '+t('חפיפה','Overlap'):'')+'</p>'+
    fallbackLabel(row,true)+candidates(row.candidates)+wordDetails(row,idx)+
    (source!=='demo'?'<p>'+t('שיוך קול משוער בתוך ההקלטה הזאת בלבד. המספר אינו מזהה אדם בהקלטות אחרות.','Voice labels are estimates within this recording. The same number in another recording need not be the same person.')+'</p>':'')+
    (row.model?'<small>'+t('מודל או מקור','Model or source')+'</small><code>'+esc(row.model)+'</code>':'')+
    (Number.isFinite(row.offsetMs)?'<small>'+t('היסט שמע','Media offset')+'</small><code>'+withMs(row.offsetMs)+'</code>':'')+
    (row.part!=null?'<small>'+t('חלק','Part')+'</small><code>'+esc(row.part)+'</code>':'')+
    (Number.isFinite(row.partOffsetMs)?'<small>'+t('זמן בחלק','Time within part')+'</small><code>'+withMs(row.partOffsetMs)+'</code>':'')+
    '<small>'+t('מזהה הקלטה','Recording ID')+'</small><code>'+esc(row.sessionId)+'</code>'+
    '<small>'+t('מזהה קטע','Excerpt ID')+'</small><code>'+esc(row.id)+'</code>');
}
// This panel reads only its own recording, even when the underlying map is
// filtered to another project, date or source. No live text preference persists.
// The caption draft belongs to its DOM node for this visible tab only. It
// never enters the evidence rows, the snapshot signature, or saved settings.
function closedRecapLabel(){
  return state.analysisWaitingForResume===true?t('הצגת טקסט שמור','Show saved text'):t('הצגת טקסט חי','Show live text');
}
function captionId(){
  if(!native||document.hidden||dialogMode!=='recorder'||!modal.open||
    !recap?.live||recap.tab!=='words'||recap.error||recap.pausePending||recap.captionFailed||
    state.status!=='recording'||state.analysisWaitingForResume===true||state.id!==recap.id||engine.hebrewEnabled!==true||
    engine.captionAvailable!==true||!$('#recap-stream'))return null;
  return recap.id;
}
function releaseCaption(){
  const prior=liveCaption;
  if(!prior)return;
  liveCaption=null;
  clearTimeout(prior.timer);
  prior.node.querySelector('.caption-text').textContent='';
  prior.node.remove();
  call('caption',{id:prior.id,active:false},true);
}
function pollCaption(){
  const current=liveCaption;
  if(!current||current.id!==captionId()){releaseCaption();return}
  const reply=call('caption',{id:current.id,active:true},true);
  if(current!==liveCaption)return;
  if(reply.ok!==true||typeof reply.text!=='string'||typeof reply.interrupted!=='boolean'){
    // A failed bridge should not be polled continuously. Reopening Words
    // explicitly permits another attempt.
    if(recap)recap.captionFailed=true;
    releaseCaption();return;
  }
  const body=current.node.querySelector('.caption-text');
  current.node.querySelector('.caption-gap').hidden=!reply.interrupted;
  const text=reply.text.slice(-512)||(reply.interrupted?
    t('הטיוטה נקטעה. הסתירו והציגו שוב כדי לנסות מחדש.','Draft interrupted. Hide and reopen text to retry.'):
    t('ממתינים לדיבור…','Waiting for speech…'));
  if(body.textContent!==text){
    body.textContent=text;
    body.scrollTop=body.scrollHeight;
  }
  current.timer=setTimeout(pollCaption,500);
}
function syncCaption(){
  const id=captionId();
  if(liveCaption&&id!==liveCaption.id)releaseCaption();
  if(!id)return;
  if(liveCaption){
    // New sealed excerpts can replace the recap. Preserve the current
    // caption node and cadence while the same session remains open.
    if(!liveCaption.node.isConnected)$('#recap-stream').before(liveCaption.node);
    return;
  }
  const node=document.createElement('section');
  node.id='live-caption';
  node.setAttribute('aria-labelledby','caption-heading');
  node.setAttribute('aria-live','off');
  node.innerHTML='<div><strong id="caption-heading">'+
    t('טיוטה חיה · לא מאומתת · לא נשמרת','Live draft · unverified · not saved')+'</strong>'+
    '<span class="caption-gap" hidden>'+t('קטיעה','Gap')+'</span></div><div class="caption-text" dir="auto"></div>';
  $('#recap-stream').before(node);
  liveCaption={id,node};
  pollCaption();
}
function clearRecap(){
  releaseCaption();
  clearTimeout(recapTimer);recapTimer=null;recap=null;
  if($('#recap'))$('#recap').replaceChildren();
  if($('#recap-toggle')){
    $('#recap-toggle').setAttribute('aria-expanded','false');
    $('#recap-toggle').textContent=closedRecapLabel();
  }
  modal.classList.remove('with-recap');
}
function recapTime(row){
  return '<bdi>'+displayDate(row.startedAt,{day:'numeric',month:'short'})+' · '+clock(row.startedAt)+':'+two(new Date(row.startedAt).getSeconds())+'</bdi>';
}
function recapWordDetails(row){
  const raw=row.originalText??row.text;
  const initial=raw===row.text?'':'<div class="original"><span class="source-label">'+
    t('תמלול ראשוני · לא מאומת','Initial transcript · unverified')+'</span><blockquote dir="auto">'+esc(raw)+'</blockquote></div>';
  const words=row.words;
  const aligned=row.timing!=='window'&&Array.isArray(words)&&words.length&&words.length<=1024&&
    words.every((w,i)=>w&&typeof w.text==='string'&&wordSpan(row,w)&&(!i||words[i-1].end_ms<=w.start_ms))&&
    words.map(w=>w.text).join('')===raw;
  let body=t('אין תזמון תקין למילים בודדות.','No reliable word timing.');
  if(aligned){
    const limit=24;
    const entries=words.slice(-limit).map(w=>'<li><span dir="auto">'+esc(w.text)+'</span>'+
      '<bdi dir="ltr">'+withMs(w.start_ms)+' – '+withMs(w.end_ms)+'</bdi>'+
      (unresolvedWord(w)?'<small>'+t('שיוך לבדיקה','Check attribution')+(w.overlap_ms>0?' · '+t('חפיפה','Overlap'):'')+'</small>':'')+'</li>').join('');
    body=(words.length>limit?t('24 המילים האחרונות · ','Last 24 words · '):'')+
      wordEstimate(row)+
      '<ol class="recap-words">'+entries+'</ol>';
  }
  return '<details><summary>'+(initial?t('נוסח ראשוני ותזמון','Initial wording and timing'):t('תזמון מילים','Word timing'))+
    (aligned?' · '+words.length:'')+'</summary>'+initial+body+'</details>';
}
function recapSource(row){
  const voice=(turns.valid(row)?'':t('קול משוער','Estimated voice')+' · ')+'<bdi>'+esc(voiceName(row))+'</bdi>';
  return '<div class="recap-meta">'+recapTime(row)+'<span>'+voice+'</span></div>'+
    (row.overlap?'<span class="tag warn">'+t('חפיפה אפשרית','Possible overlap')+'</span>':'')+
    fallbackLabel(row)+sourceLine(row)+recapWordDetails(row);
}
function recapTopics(rows){
  const groups=[];
  for(const row of rows){
    if(staleRow(row)||vote(row)==='rejected')continue;
    const paths=row.topics.filter(p=>p.length&&p.every(v=>v.trim()));
    if(!paths.length)continue;
    const key=JSON.stringify(paths);
    if(groups.at(-1)?.key===key)continue;
    groups.push({key,row,paths});
  }
  return groups;
}
function recapBody(){
  const {recent,topics,actions,tab,live,more}=recap;
  const list=tab==='words'?recent:tab==='topics'?topics.map(g=>g.row):actions;
  const hints={
    words:t('עד 8 קטעים אחרונים · החדש ביותר ראשון','Up to 8 latest excerpts · newest first'),
    topics:t('רצף הנושאים המשוער ב־8 הקטעים האחרונים · מהאחרון לראשון','Estimated topic changes across the latest 8 excerpts · newest first'),
    actions:t('עד 4 הצעות אחרונות שטרם נבדקו · ללא ביצוע פעולה','Up to 4 recent pending proposals · no action is executed')
  };
  const empty=tab==='words'?live&&engine.state!=='ready'?processing():t('אין תמלול זמין להקלטה זו עדיין.','No transcript available for this recording yet.'):
    tab==='topics'?t('לא נמצאו נושאים בקטעים האחרונים.','No recent topic suggestions.'):
    t('אין הצעות עדכניות בין התוצאות האחרונות.','No current proposals among these results.');
  const cards=list.map((row,i)=>{
    const paths=tab==='topics'?topics[i].paths:staleRow(row)||vote(row)==='rejected'?[]:row.topics.slice(0,1);
    const labels=paths.map(p=>'<bdi>'+esc(p.join(' / '))+'</bdi>').join(' · ');
    const control=live?'':button('recapSource',t('מעבר למקור','Open source'),'link','data-index="'+i+'"')+
      (tab==='actions'?button('recapReview',t('בדיקת הצעה','Review proposal'),'link','data-index="'+i+'"'):'');
    const title=tab==='actions'?'<strong class="recap-proposal">'+t('הצעה למשימה','Action proposal')+'</strong>':'';
    const body=tab==='topics'?'<details class="recap-branch"><summary>'+recapTime(row)+'<strong>'+labels+'</strong></summary>'+
      recapSource(row)+'</details>':title+(labels?'<div class="recap-path">'+labels+'</div>':'')+recapSource(row);
    return '<article>'+body+(control?'<div class="actions">'+control+'</div>':'')+'</article>';
  }).join('');
  const all=tab==='actions'&&more&&!live?button('recapAll',t('כל המשימות הממתינות בתמליל','All pending actions in transcript'),'soft expand'):'';
  return '<small>'+hints[tab]+'</small>'+(cards||'<p>'+empty+'</p>')+all;
}
function paintRecap(){
  const {recent,topics,actions,tab,more,error}=recap;
  const options=[['words',t('מילים','Words'),recent.length],['topics',t('נושאים','Topics'),topics.length],
    ['actions',t('משימות','Actions'),actions.length+(more?'+':'')]];
  const tabs=options.map(([key,name,count])=>button('recapTab',name+' <bdi dir="ltr">'+count+'</bdi>',
    'recap-tab'+active(tab===key),flag(tab===key)+' data-value="'+key+'" aria-controls="recap-stream"')).join('');
  $('#recap').innerHTML=(error?'<p role="status">'+t('לא ניתן לטעון את הסקירה.','Unable to load recap.')+'</p>':
    '<div class="recap-tabs" role="group" aria-label="'+t('תצוגת ההקלטה','Recording view')+'">'+tabs+'</div>')+
    '<div id="recap-refresh" role="status" '+(error||recap.dirty?'':'hidden')+'>'+
    button('recapRefresh',icon('reset')+(error?t('ניסיון נוסף','Retry'):t('יש עדכונים · רענון','Updates available · Refresh')),'link')+'</div>'+
    (error?'':'<div id="recap-stream" tabindex="0" role="region" aria-label="'+options.find(o=>o[0]===tab)[1]+'">'+recapBody()+'</div>');
  syncCaption();
}
function loadRecap(changed=false){
  if(!recap||!$('#recap')||document.hidden)return;
  clearTimeout(recapTimer);recapTimer=null;
  const {id,live}=recap;
  if(!id||(live&&(!recording()||id!==state.id))){clearRecap();return}
  const fetchRows=(limit,fields={})=>{
    const r=call('query',{from:0,to:4100000000000,sessionId:id,offset:0,limit,...fields},true);
    if(!r.ok||!Array.isArray(r.items)||r.items.length>limit||r.items.some(i=>!validItem(i)||i.sessionId!==id))return null;
    // Match Ledger's descending wall time, then descending offset for ties.
    return {rows:r.items.sort((a,b)=>b.startedAt-a.startedAt||(b.offsetMs||0)-(a.offsetMs||0)),more:r.more===true};
  };
  const recent=fetchRows(8);
  const pending=recent&&fetchRows(4,{kind:'action',decision:'pending'});
  // Older Android workers announce sealed segments, pause changes and
  // committed evidence through the same generic "changed" event.
  const signature=pending?JSON.stringify([recent,pending].map(r=>[r.more,...r.rows.map(row=>[row.id,row.revision||0])])):null;
  if(changed&&signature===recap.signature){
    if(recap.dirty){recap.dirty=false;$('#recap-refresh').hidden=!recap.error}
    return;
  }
  const stream=$('#recap-stream');
  // Do not move the list under a reader inspecting a previous result.
  if(changed&&pending&&(!recap.live||recap.tab!=='words'||stream?.scrollTop>1||stream?.querySelector('details[open]')||
     stream?.contains(document.activeElement)||window.getSelection()?.isCollapsed===false)){
    recap.dirty=true;$('#recap-refresh').hidden=false;return;
  }
  const focused=$('#recap').contains(document.activeElement);
  recap.signature=signature;
  recap.dirty=false;
  recap.error=!pending;
  recap.recent=pending?recent.rows:[];
  recap.actions=pending?pending.rows.filter(row=>row.kind==='action'&&vote(row)==='pending'&&!staleRow(row)):[];
  recap.more=!!pending?.more;
  recap.topics=recapTopics(recap.recent);
  paintRecap();
  if(focused)$('#recap .active, #recap-refresh:not([hidden]) button')?.focus({preventScroll:true});
}
function openRecap(id,live){
  if(!id||!$('#recap')||document.hidden)return;
  recap={id,live,tab:'words'};
  if(live){
    $('#recap-toggle').setAttribute('aria-expanded','true');
    $('#recap-toggle').textContent=t('הסתרת טקסט','Hide text');
  }
  modal.classList.add('with-recap');
  loadRecap();
}
function recapChanged(id){
  if(!recap||recapTimer||document.hidden||(id&&recap.id!==id))return;
  recapTimer=setTimeout(()=>{
    recapTimer=null;
    loadRecap(true);
  },220);
}
function transport(){
  const paused=state.status==='paused';
  return ['paused','recording'].includes(state.status)?button(paused?'resume':'pause',icon(paused?'play':'pause')+(paused?t('המשך','Resume'):t('השהיה','Pause')),'soft')+
    button('stop',icon('stop')+t('עצירה ושמירה','Stop and save'),'record-start'):'';
}
function recordPopup(){
  if(!native){popup('record-demo',t('הקלטה במכשיר','Record on a phone'),'<p>'+t('זו הדגמה בדפדפן. אין שימוש במיקרופון. הקלטות פרטיות זמינות באפליקציה ל־Android.','This browser preview never uses your microphone. Use the Android app for private recording.')+'</p>'+button('demo',t('לשיחה לדוגמה','Explore demo'),'primary'));return}
  if(!recording()){
    const keep=state.retentionDays?state.retentionDays+' '+t('ימים','days'):t('עד למחיקה','until deleted');
    const backup=backupStatus();
    popup('consent',t('הקלטה חדשה','New recording'),'<p>'+t('ההקלטה תישמר במכשיר ותמשיך גם כשהמסך כבוי.','Audio is saved to the phone and recording continues with the screen off.')+'</p>'+
      (backup&&backup.state!=='off'?'<p>'+t('גיבוי לתיקייה הוגדר. עותקים עשויים להסתנכרן לענן ולהישאר לאחר מחיקה.','Folder backup configured. Copies may sync to the cloud and remain after deletion.')+'</p>':'')+
      '<p>'+t('שמירה','Retention')+' · '+keep+'</p><p>'+(engine.state==='ready'?t('תמלול אוטומטי במכשיר פעיל.','Local automatic transcription is on.'):processing())+'</p>'+
      (hebrewActive()?'<p class="hebrew-warning">'+t('עברית בלבד פעילה. דיבור בשפות אחרות עלול להשתבש בתמלול.','Hebrew only is active. Other languages may be mistranscribed.')+'</p>':'')+
      '<p>'+t('יש לוודא שכל המשתתפים יודעים על ההקלטה ומסכימים לה.','Make sure everyone knows and agrees to be recorded.')+'</p>'+
      button('start',icon('mic')+t('יש הסכמה, התחלת הקלטה','Everyone agrees, start recording'),'record-start'));return;
  }
  const labels={recording:t('מקליט','Recording'),paused:t('בהשהיה','Paused'),starting:t('מתחיל','Starting'),stopping:t('מסיים ושומר','Finishing')};
  if(dialogMode==='recorder'&&$('#transport')){
    if(!recording()||recap&&state.id!==recap.id)clearRecap();
    const focused=$('#transport').contains(document.activeElement);
    $('#dialog-title').textContent=labels[state.status]||'';
    $('#transport').innerHTML=transport();
    $('#recap-toggle').disabled=!state.id;
    if(focused)$('#transport button')?.focus({preventScroll:true});
    refreshRealtime();return;
  }
  popup('recorder',labels[state.status]||'', '<div class="live"><div id="counter" dir="ltr">'+duration(state.elapsedMs)+'</div>'+
    '<div class="meter"><i id="level"></i></div><p id="saved"></p><p role="alert" id="silence"></p></div>'+
    '<div class="actions" id="transport">'+transport()+'</div>'+
    '<small id="queue">'+processing()+'</small><div class="row recap-tools">'+
    button('recapToggle',closedRecapLabel(),'link','id="recap-toggle" aria-expanded="false" aria-controls="recap" aria-describedby="queue" '+(!state.id?'disabled':''))+
    button('openLive',t('מעבר למפה החיה','View live map'),'link')+'</div><section id="recap"></section>');
  refreshRealtime();
}
function manage(){
  startAudit(selectedSession);
  const opts=[['audit','shield',t('בדיקת שלמות השמע','Check audio integrity')],['export','share',t('ייצוא שמע (AAC)','Export audio (AAC)')],['exportTimeline','share',t('ייצוא שמע וציר זמן (ZIP)','Audio + timeline (ZIP)')],['exportEvidence','share',t('ייצוא תמליל','Export transcript')],
    ['importEvidence','download',t('צירוף תמליל JSONL','Attach JSONL transcript')],
    ['process','waveform',hebrewActive()?t('תמלול בעברית בלבד','Process in Hebrew only'):t('תמלול במכשיר','Process on phone')],['removeSession','trash',t('מחיקה','Delete')]];
  if(names&&!recording())opts.unshift(['nameVoice','voices',t('מתן שם לקול','Name a voice')]);
  const imported=restore?.provenance(sessions.find(s=>s.id===selectedSession),true)||'';
  popup('tools',t('ניהול הקלטה','Manage recording'),imported+auditPanel(selectedSession)+'<div class="actions">'+opts.map(([key,glyph,name])=>button(key,icon(glyph)+name,'soft'+(key==='removeSession'?' danger':''))).join('')+'</div>');
}
function player(id,offset=0,end=null){
  const s=sessions.find(v=>v.id===id);if(!s)return;
  startAudit(id);
  selectedSession=id;
  previewEnd=end;
  if(!call('play',{id,offsetMs:Math.max(0,offset)}).ok)return;
  popup('player',t('האזנה להקלטה','Playback'),'<p>'+displayDate(s.startedAt)+' · '+clock(s.startedAt)+'</p>'+
    '<input id="seek" aria-label="'+t('מיקום בהקלטה','Seek')+'" type="range" min="0" max="'+s.durationMs+'" step="250" value="'+offset+'" dir="ltr">'+
    '<div class="row"><bdi id="playtime">'+duration(offset)+' / '+duration(s.durationMs)+'</bdi>'+button('togglePlay',icon('pause')+t('השהיה','Pause'),'soft','id="togglePlay"')+'</div>'+auditPanel(id));
}
function refreshRealtime(){
  if(!native)return;
  if(reviewMedia){
    if(recording()||state.clipPlayback!==true||!sessions.some(s=>s.id===reviewMedia.id))stopReviewAudio(true);
    else if(reviewMedia.playing&&(!state.playback?.playing||state.playback.id!==reviewMedia.id)){
      reviewMedia.playing=false;paintReviewAudio();
    }
  }
  if($('#elapsed'))$('#elapsed').textContent=duration(state.elapsedMs);
  if($('#live-saved'))$('#live-saved').textContent=duration(state.savedMs);
  if($('#processing'))$('#processing').textContent=state.muted?t('אין אות מהמיקרופון','No microphone signal'):processing();
  if(dialogMode==='recorder'){
    syncCaption();
    const toggle=$('#recap-toggle');
    if(!recap&&toggle.textContent!==closedRecapLabel())toggle.textContent=closedRecapLabel();
    const waiting=engine.captionAvailable===true&&engine.hebrewEnabled===true?
      t('השהו והמשיכו כדי להתחיל תמלול. אם לשונית המילים פתוחה תופיע גם טיוטה חיה.',
        'Pause and resume to start transcription. A live draft will appear if Words is open.'):waitingForAnalysis();
    const queue=$('#queue'),message=state.analysisWaitingForResume===true?waiting:processing();
    if(queue.textContent!==message)queue.textContent=message;
    $('#counter').textContent=duration(state.elapsedMs);
    $('#saved').textContent=t('נשמר מקומית','Saved locally')+' · '+duration(state.savedMs);
    const warning=state.muted?t('אין אות מהמיקרופון. בדקו אם אפליקציה אחרת משתמשת בו.','No microphone signal. Check whether another app is using it.'):'';
    if($('#silence').textContent!==warning)$('#silence').textContent=warning;
    $('#level').style.width=Math.min(100,Math.max(0,100*(state.level||0)))+'%';
  }
  if(dialogMode==='player'){
    const p=state.playback;
    if(previewEnd!=null&&p?.id===selectedSession&&p.playing&&p.offsetMs>=previewEnd){
      previewEnd=null;call('pausePlayback',{},true);
    }
    if(!$('#seek').matches(':active')&&p?.id===selectedSession)$('#seek').value=p.offsetMs;
    $('#playtime').textContent=duration(Number($('#seek').value))+' / '+duration(Number($('#seek').max));
    const label=p?.playing?icon('pause')+t('השהיה','Pause'):icon('play')+t('השמעה','Play');
    if($('#togglePlay').innerHTML!==label)$('#togglePlay').innerHTML=label;
  }
}
// Opaque catalog revisions live only in this WebView. A restart or an expired
// token can return a complete replacement. Never merge a partial response.
function refreshCatalog(force){
  const since=force?null:catalogRevision;
  function apply(result,incremental){
    if(!result.ok)return null;
    const revision=typeof result.revision==='string'&&result.revision?result.revision:null;
    const full=Array.isArray(result.sessions);
    if(!full&&(!incremental||!revision))return null;
    if(result.unchanged===true){
      if(full||result.changes!=null||result.removed!=null)return null;
      catalogRevision=revision;
      return {touched:new Set()};
    }
    if(full&&(result.changes!=null||result.removed!=null))return null;
    const rows=full?result.sessions:result.changes,removed=full?[]:result.removed;
    if(!Array.isArray(rows)||!Array.isArray(removed))return null;
    const okId=id=>typeof id==='string'&&!!id;
    const touched=new Set(removed);
    if(touched.size!==removed.length||!removed.every(okId))return null;
    for(const row of rows){
      if(!okId(row?.id)||!Number.isFinite(row.startedAt)||touched.has(row.id))return null;
      touched.add(row.id);
    }
    const next=full?[]:sessions.filter(s=>!touched.has(s.id));
    for(const row of rows)next.push(row);
    sessions=next.sort((a,b)=>b.startedAt-a.startedAt);
    catalogRevision=revision;
    return {full,touched};
  }
  const update=apply(call('list',force?{refresh:true}:since?{since}:{},true),!!since);
  if(update)return update;
  if(since){
    const complete=apply(call('list',{},true),false);
    if(complete)return complete;
  }
  return {error:true};
}
function updateLibrary(update,oldId){
  const list=$('#session-list');
  const focused=modal.open?null:document.querySelector(':focus-visible');
  if(!list||update.full||!sessions.length||!list.firstElementChild){
    $('#main').innerHTML=library();
  }else if(update.touched){
    const {touched}=update;
    if(oldId!==state.id){if(oldId)touched.add(oldId);if(state.id)touched.add(state.id)}
    if(!touched.size)return;
    const cards=new Map([...list.children].map(card=>[card.dataset.session,card]));
    for(const id of touched)cards.get(id)?.remove();
    // Insert only changed cards. Preserve focus and scroll in unaffected rows.
    let next=null;
    for(let i=sessions.length-1;i>=0;i--){
      const session=sessions[i];
      if(touched.has(session.id)||!cards.has(session.id)){
        const template=document.createElement('template');
        template.innerHTML=sessionCard(session);
        next=list.insertBefore(template.content.firstElementChild,next);
      }else next=cards.get(session.id);
    }
  }
  afterKeyboardRender(focused);
}
function refresh(list=false,force=false,paint=true){
  if(!native)return;
  const prior=state.status,priorId=state.id;
  const s=call('state',{},true);if(s.ok)state=s;
  const changed=prior!==state.status||(recording()&&priorId!==state.id);
  let catalog;
  if(list||changed){
    catalog=refreshCatalog(force);
    if(!catalog.error)finder?.catalog();
    const r=call('engine',{},true);if(r.ok)engine=r;
    if(force&&catalog.error)toast(t('לא ניתן לרענן את הארכיון.','Could not refresh the library.'));
    if(!catalog.error&&recap&&!recap.live&&!sessions.some(s=>s.id===recap.id))close();
  }
  if(changed){
    if(recap?.live)recap.pausePending=false;
    if(recording())names?.changed();
    if(!recording())liveFollow=false;
    if(dialogMode==='recorder'||dialogMode==='consent'||awaitingStart){
      awaitingStart=false;
      if(recording())recordPopup();
      else {close();page='library'}
    }
    chrome();
  }
  if(paint&&catalog&&page==='library')updateLibrary(catalog,priorId);
  if(paint&&(list||changed)&&page==='prefs')$('#main').innerHTML=settings();
  refreshRealtime();
}
window.atlasEvent=(event)=>{
  if(typeof event==='string')try{event=JSON.parse(event)}catch{return}
  if(!event)return;
  if(event.type==='evidence')names?.changed(event.sessionId);
  if(event.type==='evidence'||event.type==='changed')recapChanged(event.sessionId);
  if(event.type==='backup'){refreshBackup();return}
  if(event.type==='restore'){restore?.update();return}
  if(event.type==='integrity'&&event.report&&audits.has(event.id)){
    audits.set(event.id,event.report);
    for(const section of document.querySelectorAll('[data-audit]'))
      if(section.dataset.audit===event.id)section.outerHTML=auditPanel(event.id);
    return;
  }
  if(event.type==='error'){
    awaitingStart=false;
    lastError=event.error||t('אירעה שגיאה','An error occurred');
    toast(lastError);
  }
  if(event.type==='exported')toast(t('הייצוא הסתיים','Export complete'));
  if(event.type==='changed'||event.type==='evidence'||event.type==='engine'){
    if(replay&&source==='device'&&event.type!=='engine')replay.key='';
    refresh(true);
    if(source==='device'&&['map','transcript','daily'].includes(page)){
      if(!modal.open&&!drag)render();
      else deferredData=true;
    }
  }
};
async function importFile(f){
  try{
    if(!f||f.size>8*1024*1024)throw Error();
    const lines=(await f.text()).split(/\r?\n/).filter(l=>l.trim());
    if(!lines.length||lines.length>12000)throw Error();
    const parsed=lines.map(line=>JSON.parse(line));
    if(!parsed.every(i=>validItem(i)&&i.text.length<=20000&&i.topics.length<50&&i.topics.every(p=>p.length<=24)))throw Error();
    imported=parsed.sort((a,b)=>a.startedAt-b.startedAt);
    close();changeSource('file');
  }catch{toast(t('קובץ JSONL לא תקין או גדול מ־8 MB','Invalid JSONL or file larger than 8 MB'))}
}
function go(next){
  finder?.forget();
  if(next!==page||returnPoint){discardReplay();returnPoint=null;pinnedExcerpt=null}
  if(page==='daily'&&page!==next)decision='';
  close();page=next;indexPage=0;
  if(next==='library'||next==='prefs')refresh(true,false,false);
  render();window.scrollTo(0,0);
}
function move(steps){
  const ms=shift(focus,scale,steps);
  if(new Date(ms).getFullYear()<1970||new Date(ms).getFullYear()>2099)return;
  focus=ms;whole=false;showAll=false;render();
}
function jump(ms,unit){
  focus=ms;scale=unit;showAll=false;whole=false;render();
}
async function verifiedExcerpt(row,wordIndex){
  popup('local-audio',t('קטע שמע מקומי','Local audio clip'),
    '<p>'+t('היסט בחלק המקורי','Original part offset')+' · <bdi>'+withMs(row.partOffsetMs)+'</bdi></p>'+
    '<p id="media-status" role="status"></p><audio controls hidden></audio>');
  const status=$('#media-status'),audio=modal.querySelector('audio');
  status.textContent=t('המחשב בודק את קובץ המקור ומכין קטע קצר…','Verifying the source and preparing a short clip on this computer…');
  clipRequest=new AbortController();
  const request=clipRequest;
  const failed=()=>{if(status.isConnected)status.textContent=t('לא ניתן לאמת או לנגן את הקטע. בדקו את קובץ המקור ואת השרת המקומי.','Could not verify or play this clip. Check the original file and the local server.')};
  try{
    const clip=await window.AtlasClip(row.anchor,wordIndex,request.signal);
    if(!status.isConnected||request.signal.aborted)return;
    playingUrl=URL.createObjectURL(clip);
    audio.onerror=failed;
    audio.onloadedmetadata=()=>{
      if(!status.isConnected)return;
      audio.hidden=false;
      status.textContent=t('קובץ המקור תואם. קטע של עד 22 שניות.','Source file matches. Clip limited to 22 seconds.');
      audio.play().catch(()=>{}); // Some browsers require a second gesture. Native controls remain visible.
    };
    audio.src=playingUrl;
  }catch{failed()}
  finally{if(clipRequest===request)clipRequest=null}
}
function localAudio(row,clip=false,wordIndex){
  const match=archive?.media(row);
  if(!match||!Number.isFinite(row.partOffsetMs))return;
  if(typeof window.AtlasClip==='function'){verifiedExcerpt(row,wordIndex);return}
  popup('local-audio',t('האזנה לקובץ מקומי','Listen to local audio'),
    '<p>'+t('לבחירה ידנית של קובץ המקור. שם הקובץ, הגודל וערך SHA-256 ייבדקו בדפדפן לפני ההשמעה.','Choose the original file. The browser checks its name, size and SHA-256 digest before playback.')+'</p>'+
    '<code>'+esc(match.basename)+'</code><p><bdi>'+size(match.bytes)+' · '+duration(row.partOffsetMs)+'.'+String(row.partOffsetMs%1000).padStart(3,'0')+'</bdi></p>'+
    '<input id="local-file" type="file" aria-label="'+t('קובץ שמע','Audio file')+'"><p id="media-status" role="status"></p><audio controls hidden></audio>');
  const input=$('#local-file'),status=$('#media-status'),audio=modal.querySelector('audio');
  if(match.bytes>256*1024*1024||!window.crypto?.subtle){
    input.disabled=true;
    status.textContent=t('אימות מקומי אינו זמין בדפדפן זה או שהחלק גדול מ־256 MiB. השתמשו בזמן שלמעלה בנגן מקומי.','Browser verification unavailable or part over 256 MiB. Use the displayed offset in a local player.');return;
  }
  input.addEventListener('change',async()=>{
    const file=input.files?.[0];if(!file)return;
    if(playingUrl){audio.pause();audio.hidden=true;URL.revokeObjectURL(playingUrl);playingUrl=null}
    input.disabled=true;
    try{
      if(file.name!==match.basename||file.size!==match.bytes)throw Error();
      status.textContent=t('בודק את הקובץ…','Verifying file…');
      const digest=await crypto.subtle.digest('SHA-256',await file.arrayBuffer());
      const hex=Array.from(new Uint8Array(digest),x=>x.toString(16).padStart(2,'0')).join('');
      if(hex!==match.sha256)throw Error();
      if(!input.isConnected)return;
      status.textContent=t('הקובץ תואם. לחצו על הפעלה.','File matches. Press play.');
      audio.onerror=()=>{if(input.isConnected)status.textContent=t('הקובץ תואם, אך הנגן לא הצליח לפתוח אותו.','File matches, but the browser could not play it.')};
      audio.onloadedmetadata=()=>{
        const seconds=row.partOffsetMs/1000;
        if(Number.isFinite(audio.duration)&&audio.duration<=seconds){
          status.textContent=t('זמן הקטע מחוץ לטווח שהנגן זיהה.','Offset falls outside the detected media duration.');return;
        }
        audio.currentTime=seconds;audio.hidden=false;
        if(clip){
          const end=seconds+Math.min(20,Math.max(.35,((row.endAt||row.startedAt+10000)-row.startedAt)/1000));
          audio.ontimeupdate=()=>{if(audio.currentTime>=end){audio.pause();audio.ontimeupdate=null}};
        }
      };
      playingUrl=URL.createObjectURL(file);audio.src=playingUrl;
    }catch{status.textContent=t('הקובץ אינו תואם או שהאימות נכשל.','File mismatch or verification failure.')}
    finally{input.disabled=false;input.value=''}
  });
}
function openAnchor(){
  const match=/^#e-([0-9]{1,6})$/.exec(location.hash);
  const row=match&&archive.anchor(Number(match[1]));
  if(!row)return false;
  rememberReplay();
  close();clearFilters();whole=false;cumulative=false;
  page='transcript';focus=row.startedAt;scale=0;showAll=true;
  loadItems();
  const i=items.indexOf(row);
  if(i<0)return false;
  offset=Math.floor((items.length-i-1)/pageSize)*pageSize;
  render();
  requestAnimationFrame(()=>{
    const target=document.getElementById('e-'+row.anchor);
    target?.focus({preventScroll:true});target?.scrollIntoView({block:'center'});
  });
  return true;
}
function click(target){
  const action=target.dataset.act,{value,id,index,path}=target.dataset;
  if(replay&&action!=='playReplay')pauseReplay();
  if(['prev','next','scale','today','interval','focusMinute','older','newer','sessionTranscript','cumulative'].includes(action))liveFollow=false;
  switch(action){
    case 'skip':
      focusSection(value==='nav'?$('#nav .active.navlink')||$('#nav .navlink'):value==='readings'?$('#readings h2'):
        value==='v-current'?$('.v-queue'):$('#replay-range')||$('#dial'));
      return;
    case 'replay':startReplay();return;
    case 'endReplay':discardReplay();offset=0;render();return;
    case 'previousEvent':case 'nextEvent':stepReplay(action==='nextEvent');return;
    case 'playReplay':runReplay();return;
    case 'pace':replay.overview=!replay.overview;render();return;
    case 'zoomOut':case 'zoomIn':zoomReplay(action==='zoomIn'?-1:1);return;
    case 'historySource':case 'preview':case 'summaryInspect':
      if(source==='device'&&offset){offset=0;render()}
      if(action==='historySource'&&!replay?.citation?.row){toast(citationGone());return}
      if(source==='file'||action!=='summaryInspect')evidenceDialog(previewSource());else reviewDialog(previewSource());
      return;
    case 'historyTrack':seekLane(target,'next');return;
    case 'returnReplay':restoreReplay();return;
    case 'home':go('map');return;
    case 'daily':{
      scale=2;whole=false;cumulative=false;liveFollow=false;offset=0;showAll=false;
      decision=decision||'pending';go('daily');return;
    }
    case 'vote':decision=value;showAll=false;break;
    case 'clearVote':decision='';break;
    case 'dayProject':dayProject();return;
    case 'pathsNext':case 'pathsPrev':assignmentOffset=Math.max(0,assignmentOffset+(action==='pathsNext'?100:-100));break;
    case 'voices':if(archive&&window.AtlasVoices)go(action);return;
    case 'map':case 'transcript':case 'library':case 'prefs':go(action);return;
    case 'language':
      english=!english;setPref('lang',english?'en':'he');if(!archive)sample=createAtlasDemo(english);
      if(source==='demo')clearFilters();break;
    case 'prev':move(-1);return;
    case 'next':move(1);return;
    case 'older':case 'newer':
      offset=Math.max(0,offset+(action==='older'?activePageSize():-activePageSize()));
      showAll=false;render();if(archive)$('#readings').scrollIntoView();else window.scrollTo(0,0);return;
    case 'today':discardReplay();focus=archive||source==='demo'?sample.pivot:source==='file'?imported.at(-1).startedAt:Date.now();scale=2;whole=false;cumulative=false;clearFilters();break;
    case 'allTime':case 'actions':case 'projectView':case 'dayView':
      clearFilters();whole=action!=='dayView';cumulative=false;scale=2;
      if(action==='dayView')focus=Number(value);
      if(action==='actions')pickedKind='action';
      if(action==='projectView')project=value;
      go(action==='actions'?'transcript':'map');return;
    case 'nextIndex':case 'prevIndex':indexPage=Math.max(0,indexPage+(action==='nextIndex'?1:-1));render();window.scrollTo(0,0);return;
    case 'localAudio':localAudio(sourceAt(index),target.dataset.clip==='true');return;
    case 'calendar':picker();return;
    case 'cumulative':whole=false;cumulative=!cumulative;break;
    case 'branch':{
      const next=JSON.parse(path);
      if(!matches(next,topic))related=[];
      topic=next;showAll=false;break;
    }
    case 'relation':{
      const [left,right]=JSON.parse(path);
      related=[...topic,right];topic=[...topic,left];showAll=false;break;
    }
    case 'clearRelated':related=[];break;
    case 'fold':foldTopic(target);return;
    case 'tree':treeView=!treeView;treePage=0;break;
    case 'treePrev':case 'treeNext':treePage=Math.max(0,treePage+(action==='treePrev'?-1:1));break;
    case 'rootTopic':topic=[];related=[];break;
    case 'interval':if(page==='daily')page='transcript';jump(Number(value),whole?2:Math.max(0,scale-1));return;
    case 'focusMinute':jumpToSource(sourceAt(index));return;
    case 'scale':jump(replay?.at??focus,Number(value));return;
    case 'kind':pickedKind=value;break;
    case 'clearKind':pickedKind='';showAll=false;break;
    case 'sort':newestFirst=!newestFirst;break;
    case 'showAll':showAll=!showAll;break;
    case 'filters':filterPopup();return;
    case 'project':project=value;break;
    case 'clear':close();clearFilters();break;
    case 'search':search();return;
    case 'findArchive':finder?.open({q:$('#search-input')?.value||''});return;
    case 'returnFind':finder?.restore();return;
    case 'clearSearch':query='';break;
    case 'clearProject':project='';if(modal.open)close();break;
    case 'clearSpeaker':speaker='';break;
    case 'clearRelevance':relevance=0;break;
    case 'clearSession':onlySession='';break;
    case 'inspect':evidenceDialog(items[index]);return;
    case 'wordPage':
      $('#word-page').innerHTML=wordRows(sourceAt(index),index,Number(value));$('#word-page').scrollIntoView({block:'start'});return;
    case 'wordClip':playWord(sourceAt(index),Number(value));return;
    case 'backToWord':if(returnWord)resumeWord();return;
    case 'review':reviewDialog(items[index]);return;
    case 'reviewPlay':case 'reviewPrev':case 'reviewNext':reviewAudio(action);return;
    case 'history':historyDialog(items[index]);return;
    case 'source':sourcePicker();return;
    case 'device':case 'demo':case 'file':close();changeSource(action);return;
    case 'forget':close();imported=[];changeSource('demo');return;
    case 'import':{
      close();const input=document.createElement('input');input.type='file';
      input.addEventListener('change',()=>importFile(input.files[0]));input.click();return;
    }
    case 'evidence':
      focusSection($('#readings h2'));
      $('#readings').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});return;
    case 'close':close();return;
    case 'record':refresh(true);recordPopup();return;
    case 'refreshLibrary':refresh(true,true);return;
    case 'recapToggle':
      if(recap)clearRecap();else if(recording()&&dialogMode==='recorder')openRecap(state.id,true);
      return;
    case 'recap':{
      const s=sessions.find(item=>item.id===id);
      if(!s||id===state.id)return;
      popup('recap',t('סקירת הקלטה','Recording recap'),'<small>'+displayDate(s.startedAt)+' · '+clock(s.startedAt)+
        ' · <bdi>'+duration(s.durationMs)+'</bdi></small><section id="recap"></section>');
      openRecap(id,false);return;
    }
    case 'recapTab':case 'recapRefresh':
      if(!recap)return;
      if(action==='recapRefresh')loadRecap();
      else {recap.tab=value;recap.captionFailed=false;paintRecap()}
      $('#recap .active, #recap-refresh:not([hidden]) button')?.focus({preventScroll:true});
      return;
    case 'recapReview':case 'recapSource':{
      if(!recap||recap.live)return;
      const row=(recap.tab==='topics'?recap.topics[index]?.row:recap.tab==='words'?recap.recent[index]:recap.actions[index]);
      if(!row||row.sessionId!==recap.id)return;
      source='device';
      if(action==='recapReview')reviewDialog(row);else jumpToSource(row);
      return;
    }
    case 'recapAll':{
      if(!recap||recap.live)return;
      const s=sessions.find(item=>item.id===recap.id);
      if(!s)return;
      source='device';clearFilters();onlySession=s.id;pickedKind='action';decision='pending';
      focus=s.endedAt||recap.recent[0]?.startedAt||s.startedAt+s.durationMs;
      scale=2;cumulative=true;liveFollow=false;go('transcript');return;
    }
    case 'openLive':case 'followLive':
      discardReplay();returnPoint=null;
      if(action==='followLive'&&liveFollow){liveFollow=false;break}
      close();source='device';page='map';focus=Date.now();scale=2;cumulative=true;
      clearFilters();onlySession=state.id||'';liveFollow=true;seenFrame=frame()[0];
      window.scrollTo(0,0);break;
    case 'start':
      if(source!=='device')changeSource('device');
      close();awaitingStart=call('start',{consent:true}).ok;refresh();return;
    case 'pause':case 'resume':case 'stop':
      if(action!=='resume'&&recap?.live){recap.pausePending=true;releaseCaption()}
      if(call(action).ok){refresh();if(action==='stop')go('library')}
      else if(recap?.live){recap.pausePending=false;syncCaption()}
      return;
    case 'restoreArchive':restore?.open();return;
    case 'sessionTools':selectedSession=id;manage();return;
    case 'nameVoice':names?.open(sessions.find(s=>s.id===selectedSession));return;
    case 'audit':startAudit(selectedSession,true);manage();return;
    case 'sessionTranscript':{
      const s=sessions.find(v=>v.id===id);
      if(!s)return;
      startAudit(id);
      clearFilters();source='device';onlySession=id;focus=s.endedAt||(s.id===state.id?Date.now():s.startedAt+s.durationMs);
      scale=2;cumulative=true;go('transcript');return;
    }
    case 'play':player(id);return;
    case 'clip':case 'listen':{
      const row=sourceAt(index);const s=sessions.find(s=>s.id===row.sessionId);
      if(s){
        const at=row.offsetMs??row.startedAt-s.startedAt;
        player(s.id,at,action==='clip'?at+Math.min(20000,Math.max(350,(row.endAt||row.startedAt+10000)-row.startedAt)):null);
      }
      return;
    }
    case 'togglePlay':
      if(state.playback?.playing)call('pausePlayback');else call('play',{id:selectedSession,offsetMs:Number($('#seek').value)});
      refresh();return;
    case 'removeSession':ask(t('מחיקת הקלטה','Delete recording'),t('המחיקה מהמכשיר בלתי הפיכה.','Local deletion cannot be undone.'),t('מחיקה','Delete'),'delete',true);return;
    case 'delete':case 'export':case 'exportTimeline':case 'exportEvidence':case 'importEvidence':case 'process':
      if(action==='process'&&engine.state!=='ready'){
        close();go('prefs');toast(t('תחילה יש להתקין את המודלים','Install the speech engine first'));return;
      }
      close();if(call(action,{id:selectedSession}).ok){
        if(action==='delete')audits.delete(selectedSession);
        refresh(true);if(action==='process')toast(t('נוסף לתור','Queued'));
      }return;
    case 'retention':
      if(value==='0') {call('settings',{retentionDays:0});refresh(true);return}
      ask(t('מחיקה אוטומטית','Auto-delete'),t('הקלטות חדשות יימחקו אוטומטית אחרי ','New recordings will be deleted automatically after ')+value+t(' ימים.',' days.'),t('אישור','Confirm'),'retain'+value,true);return;
    case 'bitrateKbps':case 'segmentSeconds':
      if(call('settings',{[action]:Number(value)}).ok)refresh(true);
      return;
    case 'quietCuts':
      if(typeof state.quietCuts==='boolean'&&['true','false'].includes(value)&&call('settings',{quietCuts:value==='true'}).ok)refresh(true);
      return;
    case 'backupConsent':backupConsent();return;
    case 'chooseBackup':{
      if(!native||dialogMode!=='backup-consent')return;
      const includeExisting=$('#backup-existing').checked;
      close();call('chooseBackup',{consent:true,includeExisting});refreshBackup();return;
    }
    case 'stopBackup':
      ask(t('כיבוי גיבוי','Disable backup'),t('התור יבוטל והגישה לתיקייה תוסר. עותקים קיימים וקבצים חלקיים עשויים להישאר אצל הספק.','This cancels queued copies and releases folder access. Existing copies and partial files may remain with the provider.'),t('כיבוי','Disable'),'disableBackup',true);
      return;
    case 'disableBackup':case 'retryBackup':close();call(action);refreshBackup();return;
    case 'install':ask(t('התקנת מודלים','Install models'),t('הורדה מ־<bdi>GitHub</bdi> ומ־<bdi>Hugging Face</bdi>, כ־<bdi dir="ltr">191 MB</bdi>.','Download about 191 MB from GitHub and Hugging Face.')+
      (state.status==='recording'?' '+waitingForAnalysis():state.status==='paused'?' '+t('התמלול האוטומטי יתחיל לאחר חידוש ההקלטה.','Automatic transcription starts when recording resumes.'):''),
      t('הורדה','Download'),'installEngine');return;
    case 'remove':ask(t('הסרת מודלים','Remove models'),t('תמלול נוסף ידרוש הורדה מחדש.','More processing will require another download.')+
      (supportsHebrew(engine)&&engine.hebrewState!=='absent'?' '+t('גם חבילת העברית תוסר.','The Hebrew pack will also be removed.'):'')+
      (engine.reviewAvailable===true&&engine.reviewState!=='absent'?' '+t('גם חבילת בדיקת הקולות תוסר.','The speaker review pack will also be removed.'):''),
      t('הסרה','Remove'),'removeEngine',true);return;
    case 'installEngine':case 'removeEngine':close();call(action);refresh(true);return;
    case 'offerHebrew':case 'chooseHebrew':case 'stopHebrew':hebrewDialog(action,value);return;
    case 'installHebrew':case 'removeHebrew':case 'selectHebrew':{
      if(!native||dialogMode!=='recognizer-'+action)return;
      const current=call('engine',{},true);
      close();
      if(!current.ok||!supportsHebrew(current)||hebrewSignature(current)!==target.dataset.signature){
        toast(t('הגדרות התמלול השתנו. בדקו שוב לפני ההמשך.','Speech settings changed. Review them before continuing.'));
      }else call(action,action==='installHebrew'?{consent:true}:action==='selectHebrew'?{enabled:value==='true'}:{});
      refresh(true);return;
    }
    case 'offerReview':case 'stopReview':reviewEngineAction(action==='offerReview');return;
    case 'installReview':case 'removeReview':{
      const install=action==='installReview';
      if(!native||dialogMode!==(install?'review-consent':'review-removal'))return;
      const current=call('engine',{},true);
      close();
      if(!current.ok||current.reviewAvailable!==true||
        (install&&(current.state!=='ready'||!['absent','error'].includes(current.reviewState)))){
        toast(t('הגדרות התמלול השתנו. בדקו שוב לפני ההתקנה.','Speech settings changed. Review them before continuing.'));
      }else call(action,install?{consent:true}:{});
      refresh(true);return;
    }
    default:
      if(action.startsWith('retain')){close();call('settings',{retentionDays:Number(action.slice(6))});refresh(true)}
      return;
  }
  render();
}
document.addEventListener('click',e=>{
  const target=e.target.closest('[data-act]');
  if(target?.dataset.act==='historyTrack'&&e.detail>0){e.preventDefault();seekLane(target,'near',e.clientX);return}
  if(target){e.preventDefault();click(target)}
  else if(e.target===modal){
    const r=modal.getBoundingClientRect();
    if(e.clientY>r.bottom||e.clientY<r.top||e.clientX<r.left||e.clientX>r.right)close();
  }
});
modal.addEventListener('cancel',e=>{e.preventDefault();if(returnWord)resumeWord();else close()});
modal.addEventListener('toggle',e=>{
  if(!recap||!e.target.open||!e.target.matches('#recap-stream details'))return;
  // Reveal the opened word list without scrolling the dialog or its controls.
  const stream=$('#recap-stream'),box=stream.getBoundingClientRect(),detail=e.target.getBoundingClientRect();
  const room=detail.top-box.top-4,overflow=detail.bottom-box.bottom+6;
  if(room<0||overflow>0)stream.scrollTop+=room<0?room:Math.min(room,overflow);
},true);
modal.addEventListener('change',e=>{
  if(e.target.id==='seek'&&native){previewEnd=null;call('play',{id:selectedSession,offsetMs:Number(e.target.value)})}
});
modal.addEventListener('submit',e=>{
  e.preventDefault();
  if(e.target.id==='review'){saveReview();return}
  if(e.target.id==='picker'){
    const choice=$('#date').value,time=$('#time')?.value||'12:00';
    const initial=Number(e.target.dataset.instant);
    // Keep the original UTC offset if the user chose the same repeated
    // local hour. Reject non-existent wall times instead of silently shifting.
    const ms=$('#date').defaultValue===choice&&$('#time')?.defaultValue===time?
      initial:+new Date(choice+'T'+time);
    if(!Number.isFinite(ms))return;
    const d=new Date(ms);
    if(clock(ms)!==time||d.getFullYear()+'-'+two(d.getMonth()+1)+'-'+two(d.getDate())!==choice){
      toast(t('השעה אינה קיימת ביום הזה באזור הזמן המקומי.','This local time does not exist on the selected date.'));return;
    }
    focus=ms;scale=Number($('#picker-scale')?.value??2);liveFollow=false;whole=false;
  }
  if(e.target.id==='search'){
    if(archive&&$('#all-time'))whole=$('#all-time').checked;
    query=$('#search-input').value.trim();
    if(page==='library'||page==='prefs'||page==='voices')page='transcript';
  }
  if(e.target.id==='filter'){
    speaker=$('#speaker').value;project=$('#project').value;relevance=Number($('#relevance').value);
  }
  if(e.target.id==='day-project-form')project=$('#day-project').value.trim();
  close();showAll=false;render();
});
let cursorFrame=0;
document.addEventListener('input',e=>{
  if(e.target.id!=='replay-range'||!replay)return;
  const time=Number(e.target.value);pauseReplay();replay.seek(time);e.target.value=time;
  cancelAnimationFrame(cursorFrame);
  cursorFrame=requestAnimationFrame(paintCursor);
});
document.addEventListener('visibilitychange',()=>{if(document.hidden)pauseReplay()});
document.addEventListener('keydown',e=>{
  if(e.defaultPrevented||e.altKey||e.metaKey||e.ctrlKey)return;
  if(!modal.open&&e.key==='Escape'&&(returnPoint||replay||finder?.returnable())){e.preventDefault();window.atlasBack();return}
  if(e.target.closest('.tree-row')){topicKey(e);return}
  if(replay?.history&&e.target.matches('.history-track')){
    const seek={ArrowLeft:'prev',ArrowRight:'next',Home:'first',End:'last'}[e.key];
    if(seek){e.preventDefault();seekLane(e.target,seek);return}
  }
  if(replay&&e.target.closest('#replay')){
    if(['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key)){
      e.preventDefault();stepReplay(e.key==='ArrowRight'||e.key==='ArrowUp');return;
    }
    if(['Home','End'].includes(e.key)){
      e.preventDefault();pauseReplay();replay.seek(e.key==='Home'?replay.first:replay.last);paintCursor();return;
    }
    if(e.key===' '&&e.target.id==='replay-range'){e.preventDefault();runReplay();return}
    if(['+','=','-'].includes(e.key)){e.preventDefault();zoomReplay(e.key==='-'?1:-1);return}
  }
  if(e.target.matches('#bars button')&&['ArrowRight','ArrowLeft','Home','End'].includes(e.key)){
    const cells=[...document.querySelectorAll('#bars .filled')];
    if(!cells.length)return;
    e.preventDefault();
    const position=cells.indexOf(e.target);
    const next=e.key==='Home'?0:e.key==='End'?cells.length-1:position+(e.key==='ArrowRight'?1:-1);
    const cell=cells[Math.max(0,Math.min(cells.length-1,next))];
    for(const item of cells)item.tabIndex=item===cell?0:-1;
    cell.focus({preventScroll:true});return;
  }
  if(e.target.matches('.node')){
    if(['Enter',' '].includes(e.key)){e.preventDefault();click(e.target);return}
    const nodes=['.hub','.root-node','.relation','.satellite'].flatMap(s=>[...document.querySelectorAll('.constellation '+s)]);
    const i=nodes.indexOf(e.target);
    const at={ArrowRight:i+1,ArrowDown:i+1,ArrowLeft:i-1,ArrowUp:i-1,Home:0,End:nodes.length-1}[e.key];
    if(!Number.isInteger(at))return;
    e.preventDefault();
    const target=nodes[(at+nodes.length)%nodes.length];
    for(const node of nodes)node.tabIndex=node===target?0:-1;
    target.focus({preventScroll:true});return;
  }
  if(e.target.id==='dial'){
    const [,,count,index]=dialInfo();
    const step={ArrowRight:1,ArrowLeft:-1,ArrowUp:1,ArrowDown:-1,Home:-index,End:count-index-1}[e.key];
    if(Number.isInteger(step)){e.preventDefault();if(step){liveFollow=false;move(step)}}
    else if(['+','=','-'].includes(e.key)){
      e.preventDefault();liveFollow=false;jump(focus,Math.max(0,Math.min(scales.length-1,scale+(e.key==='-'?1:-1))));
    }else return;
    ($('#dial')||$('#replay-range'))?.focus({preventScroll:true});
  }
});
function showDensity(cell,x){
  const bars=cell.parentElement,box=bars.getBoundingClientRect();
  let info=bars.querySelector('.scrub');
  if(!info){
    info=document.createElement('output');info.className='scrub';
    info.dir=english?'ltr':'rtl';info.setAttribute('aria-hidden','true');bars.append(info);
  }
  const {stamp,detail,branch}=cell.dataset;
  info.innerHTML='<bdi>'+esc(stamp)+'</bdi><span>'+esc(detail)+'</span>'+
    (branch?'<strong><bdi>'+esc(short(branch,28))+'</bdi></strong>':'');
  info.style.setProperty('--ink',cell.style.getPropertyValue('--ink'));
  const midpoint=x??(cell.getBoundingClientRect().left+cell.offsetWidth/2);
  const half=Math.min(box.width/2,120);
  info.style.left=Math.min(box.width-half,Math.max(half,midpoint-box.left))+'px';
  return info;
}
document.addEventListener('focusin',e=>{
  // Replay redraws the graph and source list. Keep assistive focus on a
  // control the reader just reached and pause before it can disappear.
  if(replayTimer!==null&&e.target.closest('.chart,#topic-history,#readings'))pauseReplay();
  if(e.target.matches('.node')&&$('#graph-cue'))$('#graph-cue').textContent=e.target.getAttribute('aria-label');
  if(e.target.matches('#bars button:focus-visible')&&!scrub)showDensity(e.target);
});
document.addEventListener('focusout',e=>{
  if(e.target.matches('#bars button')&&!scrub?.cell)$('#bars .scrub')?.remove();
});
let drag=null;
function angle(e,r){return Math.atan2(e.clientY-r.top-r.height/2,e.clientX-r.left-r.width/2)}
document.addEventListener('pointerdown',e=>{
  const bars=e.target.closest('#bars');
  if(bars&&!scrub&&e.button===0){
    scrub={id:e.pointerId,start:e.clientX,bars,rect:bars.getBoundingClientRect(),cells:[...bars.querySelectorAll('button')]};return;
  }
  const dial=e.target.closest('#dial');
  if(!dial||e.button!==0||drag)return;
  pauseReplay();
  const rect=dial.getBoundingClientRect();
  drag={id:e.pointerId,rect,angle:angle(e,rect),turn:0,steps:0,initial:focus,divisions:dialInfo()[2],
    whole,liveFollow,windowKey,offset,assignmentOffset,changed:false};
  dial.setPointerCapture(e.pointerId);
});
function updateDial(){
  if(!drag||!$('#dial'))return;
  if(source==='device'||replay){$('.period').outerHTML=periodHeader();return}
  loadItems();
  $('.chart').outerHTML=graphPanel();$('.period').outerHTML=periodHeader();
  if(topic.length)revealSelection();
}
document.addEventListener('pointermove',e=>{
  if(scrub&&e.pointerId===scrub.id){
    if(!scrub.cell&&Math.abs(e.clientX-scrub.start)<5)return;
    const {cells,rect,bars}=scrub;
    if(!bars.isConnected){scrub=null;return}
    if(!scrub.cell){
      bars.setPointerCapture(e.pointerId);
    }
    const position=Math.min(cells.length-1,Math.max(0,Math.floor((e.clientX-rect.left)/rect.width*cells.length)));
    const candidate=cells[position];
    if(scrub.cell===candidate)return;
    scrub.cell?.classList.remove('seeking');
    scrub.cell=candidate;candidate.classList.add('seeking');
    scrub.label=showDensity(candidate,e.clientX);
    return;
  }
  if(!drag||e.pointerId!==drag.id)return;
  const a=angle(e,drag.rect),delta=a-drag.angle;
  drag.turn+=Math.atan2(Math.sin(delta),Math.cos(delta));drag.angle=a;
  const steps=Math.round(drag.turn*drag.divisions/(2*Math.PI));
  if(steps===drag.steps)return;
  const ms=shift(drag.initial,scale,steps);
  if(new Date(ms).getFullYear()<1970||new Date(ms).getFullYear()>2099)return;
  drag.steps=steps;drag.changed=true;focus=ms;liveFollow=false;whole=false;
  if(source==='device'&&$('.rotor-hint'))$('.rotor-hint').textContent=t('שחרור לעדכון המפה','Release to update map');
  const current=$('#dial');if(!current)return;
  const html=dial();current.innerHTML=html.slice(html.indexOf('<svg'),-6);
  current.setAttribute('aria-valuetext',frameName());
  const [,,count,index]=dialInfo();
  const base=dialBase(index);
  current.setAttribute('aria-valuemin',String(base));
  current.setAttribute('aria-valuemax',String(base+count-1));
  current.setAttribute('aria-valuenow',String(base+index));
  cancelAnimationFrame(nextFrame);nextFrame=requestAnimationFrame(updateDial);
});
for(const type of ['pointerup','pointercancel','lostpointercapture'])document.addEventListener(type,e=>{
  if(scrub&&e.pointerId===scrub.id){
    if(type==='lostpointercapture'&&e.target!==scrub.bars)return;
    const {cell,label}=scrub;scrub=null;
    label?.remove();cell?.classList.remove('seeking');
    if(cell&&type==='pointerup')click(cell);
    return;
  }
  if(!drag||e.pointerId!==drag.id)return;
  const changed=drag.changed;
  if(type!=='pointerup'||!drag.steps){
    focus=drag.initial;
    ({whole,liveFollow,windowKey,offset,assignmentOffset}=drag);
  }
  drag=null;cancelAnimationFrame(nextFrame);
  if(changed||deferredData)render();
});
window.atlasBack=()=>{
  if(modal.open&&returnWord){resumeWord();return true}
  if(modal.open){close();return true}
  if(finder?.returnable()){finder.restore();return true}
  if(returnPoint){restoreReplay();return true}
  if(replay){discardReplay();render();return true}
  if(page!=='map'){go('map');return true}
  if(related.length){related=[];render();return true}
  if(topic.length){topic.pop();render();return true}
  if(treeView){treeView=false;render();return true}
  if(offset||query||project||speaker||pickedKind||onlySession||relevance){clearFilters();render();return true}
  if(source==='demo'&&native){changeSource('device');return true}
  return false;
};
if(native){
  refresh(true);
  // Native change events wake the UI. Continuous polling is only needed for meters and playback.
  setInterval(()=>{
    if(document.hidden||(!recording()&&!awaitingStart&&dialogMode!=='player'&&!reviewMedia?.playing))return;
    refresh();
    if(liveFollow&&recording()&&!drag){
      focus=Date.now();
      if(seenFrame!==frame()[0]){
        seenFrame=frame()[0];
        if(!modal.open)render();else deferredData=true;
      }
    }
  },350);
  setInterval(()=>{
    if(document.hidden)return;
    if(page==='prefs'&&(engine.state==='loading'||engine.hebrewState==='loading'||engine.reviewAvailable===true&&engine.reviewState==='loading')){
      const next=call('engine',{},true);
      if(next.ok&&JSON.stringify(next)!==JSON.stringify(engine)){
        const focused=modal.open?null:document.querySelector('#engine :focus-visible');
        engine=next;
        if($('#engine'))$('#engine').outerHTML=enginePanel();
        afterKeyboardRender(focused);
      }
    }
    if(!recording()&&!awaitingStart&&dialogMode!=='player')refresh();
  },5000);
  document.addEventListener('visibilitychange',()=>{
    if(document.hidden){
      stopReviewAudio();
      finder?.forget();
      if(finder?.active())close();
      if(recap?.live)clearRecap();
      else if(recap)close();
    }else{refresh(true);render();restore?.update()}
  });
  window.addEventListener('pagehide',()=>{stopReviewAudio();finder?.forget();if(finder?.active())close();if(recap?.live)clearRecap()});
}
if(archive)window.addEventListener('hashchange',openAnchor);
if(!archive||!openAnchor())render();
})();
