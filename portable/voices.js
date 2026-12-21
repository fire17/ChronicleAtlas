'use strict';
// Optional local review workspace. All source rows stay immutable. A draft is held only in this tab.
window.AtlasVoices=(()=>{
  const archive=window.AtlasArchive;
  const $=selector=>document.querySelector(selector);
  const drafts=new Map();
  const sessions=[];
  let t,esc,icon,displayDate,clock,duration,sourceLine,popup,close,toast;
  let session=0,entries=[],labels=[],runs=[],stats,from=0,to=0,binCount=1;
  let first='',second='',bucket=-1,mode='all',scope=[],queue=[],cursor=0;
  const unknown='unknown',byLabel=x=>x?.trim()?x:unknown;
  const fmt=s=>!s?t('כל הקולות','All voices'):s===unknown?t('ללא שיוך','Unassigned'):s;
  const tag=s=>'<bdi>'+esc(s)+'</bdi>';
  const pad=n=>String(n).padStart(2,'0');
  const stamp=at=>clock(at)+':'+pad(new Date(at).getSeconds());
  const full=at=>displayDate(at,{day:'numeric',month:'short',year:'numeric'})+' · '+tag(stamp(at));
  function interval(start,end){
    if(!(end>start))return full(start);
    const line=at=>stamp(at)+(start%1000||end%1000?'.'+String(at%1000).padStart(3,'0'):'');
    const startDay=displayDate(start),endDay=displayDate(end);
    if(startDay!==endDay)return startDay+' '+tag(line(start))+' – '+endDay+' '+tag(line(end));
    return startDay+' · <bdi dir="ltr">'+line(start)+' – '+line(end)+'</bdi>';
  }
  const act=(key,value,html,cls='soft',attrs='')=>'<button type="button" data-vact="'+key+'" data-v="'+value+'" class="'+cls+'" '+attrs+'>'+html+'</button>';
  const option=(value,txt,chosen)=>'<option value="'+value+'"'+(chosen?' selected':'')+'>'+esc(txt)+'</option>';
  const label=x=>'aria-label="'+esc(x)+'"';
  const okScore=x=>Number.isFinite(x)&&x>=0&&x<=1;
  const validString=(x,max)=>typeof x==='string'&&x.trim().length>0&&Array.from(x).length<=max;
  const validLabel=s=>validString(s,128)&&!/[\x00-\x1f\u202a-\u202e]/.test(s);
  const meta=(txt,n)=>'<span>'+esc(txt)+' '+tag(n)+'</span>';
  const emptyStats=()=>({assigned:0,possible:0,overlap:0,runs:0});
  function group(){
    const ids=new Map();
    for(let i=0;i<archive.rows.length;i++){
      const row=archive.rows[i];
      if(!ids.has(row.sessionId)){
        const group={indices:[],start:row.startedAt};
        ids.set(row.sessionId,group);sessions.push(group);
      }
      ids.get(row.sessionId).indices.push(i);
    }
  }
  function inspect(index){
    const row=archive.rows[index],who=byLabel(row.speaker);
    const other=new Set();
    function add(s){if(s&&s.trim()&&s!==unknown&&s!==who)other.add(s)}
    function pool(record){
      add(record.primary_speaker);add(record.secondary_speaker);
      for(const id of record.candidates||[])add(id);
    }
    pool(row);
    let overlap=!!row.overlap||row.attribution==='overlap';
    let uncertain=who===unknown||['boundary','insufficient','unconfirmed'].includes(row.attribution);
    let agree=0,disagree=0,abstain=0,scored=0,low=0;
    for(const word of row.words||[]){
      pool(word);add(word.speaker);
      if(word.overlap_ms>0||word.attribution==='overlap')overlap=true;
      if(word.review||word.speaker===unknown||['insufficient','unconfirmed','boundary'].includes(word.attribution))uncertain=true;
      if(word.cross_check==='agree')agree++;
      if(word.cross_check==='disagree')disagree++;
      if(['primary_uncertain','secondary_uncertain'].includes(word.cross_check))abstain++;
      if(okScore(word.probability)){
        scored++;
        if(word.probability<.65)low++;
      }
    }
    return {index,row,who,other:[...other],overlap,uncertain:uncertain||overlap||!!(disagree+abstain),
      agree,disagree,abstain,scored,low,run:null,duplicate:false};
  }
  function indexSession(){
    const current=sessions[session];
    entries=current.indices.map(inspect);
    from=current.start;to=from+1;
    stats=new Map();runs=[];
    const ids=new Map();
    let prior;
    for(const e of entries){
      const r=e.row;
      to=Math.max(to,r.endAt||0,r.startedAt+1);
      if(ids.has(r.id)){
        ids.get(r.id).duplicate=true;e.duplicate=true;
      }else ids.set(r.id,e);
      for(const s of [e.who,...e.other]){
        if(!stats.has(s))stats.set(s,emptyStats());
        const counts=stats.get(s);
        if(s===e.who)counts.assigned++;else counts.possible++;
        if(e.overlap)counts.overlap++;
      }
      // Consecutive same-label excerpts with a short nonnegative gap. Unassigned is never a person.
      if(e.who!==unknown&&!e.overlap&&r.endAt>r.startedAt){
        const gap=prior?r.startedAt-prior.row.endAt:Infinity;
        if(prior?.run&&prior.who===e.who&&gap>=0&&gap<=2000){
          e.run=prior.run;
          e.run.count++;e.run.last=e;
          if(e.run.count===2){runs.push(e.run);stats.get(e.who).runs++}
        }else e.run={first:e,last:e,count:1};
      }
      prior=e;
    }
    labels=[...stats.keys()].sort((a,b)=>stats.get(b).assigned-stats.get(a).assigned||stats.get(b).possible-stats.get(a).possible||a.localeCompare(b));
    binCount=Math.min(36,Math.max(1,Math.ceil((to-from)/1000)));
    for(const e of entries)e.bin=Math.min(binCount-1,Math.floor((e.row.startedAt-from)*binCount/(to-from)));
    first='';second='';mode='all';bucket=-1;cursor=0;
  }
  const hit=(e,s)=>!s||e.who===s||e.other.includes(s);
  const tick=n=>from+Math.ceil(n*(to-from)/binCount);
  function controls(){
    const names=(chosen,compare)=>{
      const options=option('',compare?t('ללא השוואה','No comparison'):fmt(''),chosen==='');
      return options+labels.map((s,i)=>compare&&s===first?'':option(i,fmt(s),chosen===s)).join('');
    };
    const title=t('קולות בהקלטה','Voice inspection');
    const selector=(key,title,items,extra='')=>'<label>'+title+'<select id="'+key+'" '+extra+'>'+items+'</select></label>';
    const modes=[
      ['all',t('כל הקטעים','All excerpts')],['assigned',t('עם שיוך','Assigned')],['possible',t('שיוך אפשרי','Candidates')],
      ['missing',fmt(unknown)],['overlap',t('חפיפה מסומנת','Overlap flagged')],['repeat',t('רצפים חוזרים','Repeated labels')],
      ['review',t('טעון בדיקה','Uncertain')],['conflict',t('מחלוקת בין מודלים','Models disagree')],
      ['asr',t('ציון ASR נמוך','Low ASR score')],['draft',t('בטיוטה','In draft')]
    ];
    return '<div class="heading"><h1>'+title+'</h1><div id="v-preview">'+previewButton()+'</div></div>'+
      '<p class="v-note">'+t('כל תווית היא השערה בהקלטה אחת. קול ממוספר אינו זיהוי של אדם. כמה קולות אפשריים יכולים להשתייך לאותו קטע.',
      'Labels are estimates within one recording. Numbers do not identify people. Several voices can be candidates for an excerpt.')+'</p>'+
      '<div class="v-controls">'+selector('v-session',t('הקלטה','Recording'),sessions.map((s,i)=>option(i,(i+1)+' · '+displayDate(s.start)+' · '+stamp(s.start),i===session)).join(''))+
      selector('v-first',t('קול','Voice'),names(first,false))+selector('v-second',t('השוואה','Compare'),names(second,true),first?'':'disabled')+
      selector('v-mode',t('סינון התור','Queue filter'),modes.map(([k,v])=>option(k,v,mode===k)).join(''))+'</div>';
  }
  function previewButton(){
    return act('preview',0,icon('share')+t('טיוטה','Draft')+' '+tag(drafts.size),'soft',drafts.size?'':'disabled');
  }
  function queueMatch(e){
    switch(mode){
      case 'assigned':return e.who!==unknown&&(!first||e.who===first||e.who===second);
      case 'possible':return first?e.other.includes(first)||!!second&&e.other.includes(second):e.other.length>0;
      case 'missing':return e.who===unknown;
      case 'overlap':return e.overlap;
      case 'repeat':return e.run?.count>1;
      case 'review':return e.uncertain;
      case 'conflict':return e.disagree>0;
      case 'asr':return e.low>0;
      case 'draft':return drafts.has(e.row.anchor);
      default:return true;
    }
  }
  function pair(){
    if(!first)return '';
    const line=(s,letter)=>{
      const stat=stats.get(s);
      return '<div class="v-compare"><strong><i>'+letter+'</i>'+tag(fmt(s))+'</strong>'+
        meta(t('כתווית','Assigned'),stat.assigned)+meta(t('כאפשרות','Candidate'),stat.possible)+
        meta(t('בחפיפה','Overlap'),stat.overlap)+meta(t('רצפים','Runs'),stat.runs)+'</div>';
    };
    const both=second?entries.filter(e=>hit(e,first)&&hit(e,second)).length:0;
    return '<section class="v-compare-wrap"><small>'+t('בכל ההקלטה','Whole recording')+'</small>'+line(first,'A')+
      (second?line(second,'B')+'<small>'+t('קטעים שבהם שתי התוויות הופיעו גם כאפשרות','Excerpts with both labels, including candidates')+' · '+tag(both)+'. '+
        t('אין בכך הוכחה לדיבור בו־זמני.','This does not establish simultaneous speech.')+'</small>':'')+'</section>';
  }
  function chart(filtered){
    const bars=Array.from({length:binCount},()=>[0,0,0]);
    for(const e of filtered){
      const bar=bars[e.bin];
      if(hit(e,first))bar[0]++;
      if(second&&hit(e,second))bar[1]++;
      if(e.overlap)bar[2]++;
    }
    const max=Math.max(1,...bars.flat());
    const stop=bucket>=0?bucket:bars.findIndex(([a,b])=>a||b);
    const cells=bars.map(([a,b,o],i)=>{
      const left=stamp(tick(i)),right=stamp(tick(i+1));
      const title=left+' – '+right+' · '+(first?'A ':'')+a+(second?' · B '+b:'')+' · '+t('חפיפה','Overlap')+' '+o;
      const height=n=>n?Math.max(3,Math.round(32*n/max)):0;
      const graphic='<svg viewBox="0 0 24 80" preserveAspectRatio="none" aria-hidden="true">'+
        '<rect class="v-a" x="2" width="20" y="'+(36-height(a))+'" height="'+height(a)+'" rx="2"/>'+
        '<rect class="v-mid" x="2" width="20" y="39" height="2"/>'+
        '<rect class="v-b" x="2" width="20" y="44" height="'+height(second?b:o)+'" rx="2"/>'+
        (o?'<rect class="v-o" x="7" width="10" y="38" height="4" rx="2"/>':'')+'</svg>';
      return act('bin',i,graphic,'v-bin',label(title)+' title="'+esc(title)+'" aria-pressed="'+(bucket===i)+'" tabindex="'+
        (i===stop?0:-1)+'" aria-keyshortcuts="ArrowLeft ArrowRight Home End"'+(!a&&!b?' disabled':''));
    }).join('');
    return '<section class="v-timeline"><div class="row"><h2>'+icon('waveform')+t('תחילת קטעים','Excerpt starts')+'</h2>'+
      (bucket>=0?act('bin',-1,icon('close')+t('כל הזמן','Full range'),'link'):'')+'</div>'+
      '<div class="v-legend"><span>'+tag(first?'A · '+fmt(first):t('כל הקטעים','All excerpts'))+'</span>'+
      '<span>'+tag(second?'B · '+fmt(second):t('חפיפה מסומנת','Flagged overlap'))+'</span>'+
      (second?'<span>'+t('חפיפה מסומנת','Flagged overlap')+'</span>':'')+'</div>'+
      '<div class="v-bars" dir="ltr" role="group" '+label(t('סינון לפי טווח זמן','Filter by time interval'))+'>'+cells+'</div>'+
      '<div class="v-stamps" dir="ltr"><bdi>'+stamp(from)+'</bdi><bdi>'+stamp(to)+'</bdi></div>'+
      '<small>'+(bucket>=0?full(tick(bucket))+' – '+full(tick(bucket+1)):full(from)+' – '+full(to))+'</small></section>';
  }
  function totals(){
    let missing=0,overlap=0,candidate=0,agree=0,disagree=0,abstain=0,scored=0,low=0,words=0,raw=0;
    for(const e of queue){
      if(e.who===unknown)missing++;
      if(e.overlap)overlap++;
      if(e.other.length)candidate++;
      if(okScore(e.row.confidence))raw++;
      agree+=e.agree;disagree+=e.disagree;abstain+=e.abstain;scored+=e.scored;low+=e.low;
      words+=e.row.words?.length||0;
    }
    return '<section class="v-totals"><h2>'+t('בתור הנוכחי','Current queue')+'</h2><div class="v-metrics">'+
      [[fmt(unknown),missing],[t('חפיפה','Overlap'),overlap],[t('מועמדים נוספים','Other candidates'),candidate]].map(([key,n])=>'<div>'+tag(n)+'<small>'+key+'</small></div>').join('')+
      '</div><small>'+t('מילים עם ציון ASR','Words with ASR scores')+' · '+tag(scored+' / '+words)+
      (scored?' · '+tag(low)+' '+t('מתחת ל־65%','below 65%'):'')+'</small>'+
      '<small>'+t('השוואת שיוך מילים','Word label comparison')+' · '+
        (agree+disagree+abstain?tag(agree)+' '+t('הסכמות','agree')+' · '+tag(disagree)+' '+t('מחלוקות','disagree')+' · '+tag(abstain)+' '+t('ללא הכרעה','uncertain'):t('לא סופקה','unavailable'))+
      '</small><small>'+t('קטעים עם שדה confidence','Excerpt confidence field present')+' · '+tag(raw+' / '+queue.length)+'</small>'+
      '<p>'+t('ציון ASR מתייחס לזיהוי מילים. ציון כללי והסכמה בין מודלים אינם אישור לזהות הקול.',
        'ASR scores measure word recognition. Neither generic confidence nor model agreement verifies identity.')+'</p></section>';
  }
  function panel(e){
    if(e.row.speakerTurns)return '<small class="notice">'+t('הקטע מחולק בין דוברים. ניתן לערוך את החלוקה במכשיר המקורי.',
      'This excerpt has separate speaker turns. Edit the split on the original device.')+'</small>';
    const r=e.row,draft=drafts.get(r.anchor),editable=!e.duplicate&&validString(r.sessionId,128)&&validString(r.id,256)&&
      (r.speaker==null||validString(r.speaker,128))&&(draft||drafts.size<4096);
    if(!editable)return '<small class="notice">'+t('העריכה אינה זמינה. בדקו את מזהי המקור ואת גודל הטיוטה.','Changes unavailable. Check source IDs and draft size.')+'</small>';
    const choices=[...new Set([e.who,...e.other,unknown])].filter(validLabel);
    const current=draft?.change.speaker||e.who;
    const custom=!choices.includes(current);
    return '<fieldset class="v-edit"><legend>'+t('שיוך לקטע הזה בלבד','Label this excerpt only')+'</legend>'+
      '<label>'+t('תווית מוצעת','Proposed label')+'<select id="v-pick">'+
        choices.map((s,i)=>option(i,fmt(s)+(s===e.who?' · '+t('בקובץ','in source'):s===unknown?'':' · '+t('אפשרות','candidate')),current===s)).join('')+
        option('-',t('תווית אחרת','Another label'),custom)+'</select></label>'+
      '<label id="v-manual" '+(custom?'':'hidden')+'>'+t('תווית ידנית','Manual label')+
      '<input id="v-new" type="text" maxlength="128" dir="auto" autocomplete="off" spellcheck="false" value="'+esc(custom&&validLabel(current)?current:'')+'"></label>'+
      '<div class="actions">'+act('stage','',icon('check')+t('הוספה לטיוטה','Add to draft'),'primary')+
        (draft?act('undo','',t('הסרה מהטיוטה','Remove from draft'),'link'):'')+'</div>'+
      '<small>'+t('השינוי נשמר זמנית בלשונית זו. שיוך קול אינו מאמת את התמליל או את זהות האדם.',
        'Changes remain in this tab. A voice label verifies neither the words nor a person’s identity.')+'</small></fieldset>';
  }
  function currentCard(){
    const e=queue[cursor];
    if(!e)return '<p class="v-empty">'+t('אין קטעים מתאימים. נסו להסיר סינון או לבחור קול אחר.','No matching excerpts. Clear a filter or select a different voice.')+'</p>'+act('clear',0,t('איפוס מסננים','Clear filters'));
    const r=e.row,draft=drafts.get(r.anchor),run=e.run?.count>1?e.run:null;
    const extra=archive.media(r)&&Number.isFinite(r.partOffsetMs);
    const people=e.other.length?'<p class="v-candidates">'+t('אפשרויות נוספות בלבד','Other candidates only')+' · '+e.other.map(tag).join(' · ')+'</p>':'';
    const repeat=run?'<div class="v-run"><small>'+tag(run.count)+' '+t('קטעים רצופים עם אותה תווית ומרווחים של עד שתי שניות.','consecutive same-label excerpts with gaps up to two seconds.')+
      ' '+tag(stamp(run.first.row.startedAt)+' – '+stamp(run.last.row.endAt))+'</small>'+
      act('run',0,t('תחילת הרצף','Run start'),'link')+act('run',1,t('סוף הרצף','Run end'),'link')+'</div>':'';
    const tools='<div class="actions">'+(extra?'<button class="soft" data-act="localAudio" data-index="'+e.index+'" data-clip="true">'+icon('play')+t('קטע שמע','Play clip')+'</button>':'')+
      '<button class="soft" data-act="inspect" data-index="'+e.index+'">'+t('פרטי מקור','Source details')+'</button>'+
      '<button class="link" data-act="focusMinute" data-index="'+e.index+'">'+t('מעבר לדקה','Go to minute')+'</button></div>';
    return '<div class="v-when"><bdi dir="ltr">#e-'+r.anchor+'</bdi><span>'+interval(r.startedAt,r.endAt)+'</span></div>'+
      '<div class="v-who"><strong>'+tag(fmt(e.who))+'</strong><span>'+ (r.attribution==='user_label'?t('תווית ידנית','User label'):t('שיוך משוער','Voice hypothesis'))+'</span>'+
      (e.overlap?'<span>'+t('חפיפה','Overlap')+'</span>':'')+(e.disagree?'<span>'+t('מחלוקת בין מודלים','Models disagree')+'</span>':'')+'</div>'+
      people+sourceLine(r)+tools+repeat+(draft?'<p class="v-staged">'+t('בטיוטה','In draft')+' · '+tag(fmt(draft.change.speaker))+'</p>':'')+panel(e);
  }
  function selection(){
    const select=$('#v-pick');
    if(!select)return null;
    if(select.value==='-')return $('#v-new').value.trim();
    const e=queue[cursor];
    return [...new Set([e.who,...e.other,unknown])].filter(validLabel)[Number(select.value)];
  }
  function refreshStage(){
    const button=$('[data-vact=stage]');if(!button)return;
    const value=selection(),e=queue[cursor],same=value===e.row.speaker;
    button.disabled=!validLabel(value)||value===unknown&&e.who===unknown;
    button.innerHTML=icon('check')+(same?t('אישור תווית בטיוטה','Draft confirmation'):t('הוספת תיקון לטיוטה','Draft correction'));
  }
  function showCurrent(){
    $('#v-current').innerHTML=currentCard();
    $('#v-count').textContent=(queue.length?cursor+1:0)+' / '+queue.length;
    $('[data-vact=prev]').disabled=cursor===0;
    $('[data-vact=next]').disabled=cursor>=queue.length-1;
    $('#v-preview').innerHTML=previewButton();
    refreshStage();
  }
  function paint(){
    scope=entries.filter(e=>(hit(e,first)||!!second&&hit(e,second))&&queueMatch(e));
    queue=bucket<0?scope:scope.filter(e=>e.bin===bucket);
    cursor=Math.max(0,Math.min(cursor,queue.length-1));
    $('#main').innerHTML='<div id="voices">'+controls()+pair()+'<div class="v-grid"><div class="v-summary">'+chart(scope)+totals()+'</div>'+
      '<section class="v-queue" tabindex="0" '+label(t('תור בדיקת קולות','Voice review queue'))+' aria-describedby="v-keys" aria-keyshortcuts="ArrowDown ArrowUp Home End Enter">'+
      '<div class="row">'+act('prev',0,t('הקודם','Previous'))+'<bdi id="v-count" aria-live="polite" dir="ltr"></bdi>'+act('next',0,t('הבא','Next'))+'</div>'+
      '<small id="v-keys">'+t('כשהתור במיקוד, דפדפו עם ↑ ↓ או עם Home ו־End. לחצו Enter לפרטי המקור.',
        'Focus the queue and use ↑ ↓, Home or End to move. Press Enter for source details.')+'</small>'+
      '<div id="v-current"></div></section></div></div>';
    showCurrent();
  }
  function setCursor(index,focus=false){
    if(!queue.length)return;
    cursor=Math.max(0,Math.min(index,queue.length-1));showCurrent();
    if(focus)$('.v-queue').focus({preventScroll:true});
  }
  function stage(){
    if(queue[cursor]?.row.speakerTurns)return;
    const e=queue[cursor],r=e.row,speaker=selection();
    if(!validLabel(speaker)||e.duplicate||speaker===unknown&&e.who===unknown)return;
    const change={sessionId:r.sessionId,id:r.id,baseRevision:r.revision??0,startedAt:r.startedAt,
      expectedSpeaker:r.speaker??null,speaker,decision:speaker===r.speaker?'confirm':'correct'};
    drafts.set(r.anchor,{session,change});
    showCurrent();$('.v-queue').focus({preventScroll:true});
    toast(t('התווית נוספה לטיוטה. קובץ המקור לא השתנה.','Label drafted. Source unchanged.'));
  }
  function preview(offset=0){
    const rows=[...drafts],stop=Math.min(offset+12,rows.length);
    if(!rows.length){close();return}
    popup('voice-preview',t('לפני הורדת תיקונים','Preview speaker changes'),
      '<p>'+t('קובץ JSON גלוי עם מזהי מקורות, זמנים ותוויות בלבד. התמליל נשאר ללא שינוי. ההורדה אינה מחילה את התיקונים.',
        'Plaintext JSON with source identifiers, times and labels. Downloading leaves transcripts and source data unchanged.')+'</p>'+
      '<div class="v-preview">'+rows.slice(offset,stop).map(([anchor,{session,change:c}])=>
        '<div><small>'+t('הקלטה','Recording')+' '+(session+1)+' · '+tag('#e-'+anchor)+' · '+t('גרסה','Revision')+' '+c.baseRevision+'</small>'+
        '<strong>'+(c.decision==='confirm'?t('אישור','Confirm'):t('תיקון','Correct'))+' · '+tag(fmt(c.expectedSpeaker||unknown))+
        (c.decision==='correct'?' → '+tag(fmt(c.speaker)):'')+'</strong>'+
        '<small>'+full(c.startedAt)+'</small></div>').join('')+'</div>'+
      (rows.length>12?'<div class="paging">'+act('preview',offset-12,t('הקודם','Previous'),'soft',offset===0?'disabled':'')+
        tag((offset+1)+'–'+stop+' / '+rows.length)+act('preview',stop,t('הבא','Next'),'soft',stop===rows.length?'disabled':'')+'</div>':'')+
      '<div class="actions">'+act('save',0,icon('download')+t('הורדת JSON','Download JSON')+' · '+rows.length,'primary')+
        act('discard',0,t('מחיקת הטיוטה','Discard draft'),'link')+'</div>');
  }
  function download(){
    if(!drafts.size||!$('#modal[open] .v-preview'))return;
    const changes=[...drafts.values()].map(item=>item.change);
    const text=JSON.stringify({schema:'atlas.speaker_patch.v1',changes},null,2)+'\n';
    const link=document.createElement('a');
    link.href=URL.createObjectURL(new Blob([text],{type:'application/json'}));
    link.download='Atlas-speaker-patch.json';
    link.click();
    setTimeout(()=>URL.revokeObjectURL(link.href),30000);
  }
  document.addEventListener('click',event=>{
    const button=event.target.closest('button[data-vact]');
    if(!button||button.disabled||!$('#voices'))return;
    const key=button.dataset.vact,n=Number(button.dataset.v);
    switch(key){
      case 'bin':{
        bucket=bucket===n?-1:n;cursor=0;paint();
        const target=$('.v-bin[data-v="'+n+'"]')||$('.v-bin[tabindex="0"]');
        for(const cell of document.querySelectorAll('.v-bin'))cell.tabIndex=cell===target?0:-1;
        target?.focus({preventScroll:true});break;
      }
      case 'prev':case 'next':setCursor(cursor+(key==='prev'?-1:1),true);break;
      case 'run':{
        const run=queue[cursor].run,target=n?run.last:run.first;
        mode='all';bucket=-1;cursor=0;paint();setCursor(queue.indexOf(target),true);break;
      }
      case 'clear':first='';second='';mode='all';bucket=-1;cursor=0;paint();$('#v-first').focus();break;
      case 'stage':stage();break;
      case 'undo':drafts.delete(queue[cursor].row.anchor);paint();$('.v-queue').focus();break;
      case 'preview':preview(n);break;
      case 'save':download();break;
      case 'discard':popup('voice-discard',t('מחיקת הטיוטה','Discard draft'),
        '<p>'+t('למחוק את כל שינויי הקול שהוכנו בלשונית זו?','Remove every voice change prepared in this tab?')+'</p>'+
        '<div class="actions">'+act('discard-all',0,t('מחיקת הטיוטה','Discard draft'),'danger solid')+act('preview',0,t('ביטול','Cancel'))+'</div>');break;
      case 'discard-all':drafts.clear();close();paint();$('.v-queue').focus();break;
    }
  });
  document.addEventListener('change',event=>{
    const {id,value}=event.target;
    if(!$('#voices'))return;
    switch(id){
      case 'v-session':session=Number(value);indexSession();break;
      case 'v-first':first=labels[value]||'';if(!first||first===second)second='';break;
      case 'v-second':second=labels[value]||'';break;
      case 'v-mode':mode=value;break;
      case 'v-pick':$('#v-manual').hidden=value!=='-';refreshStage();if(value==='-')$('#v-new').focus();return;
      default:return;
    }
    bucket=-1;cursor=0;paint();$('#'+id).focus({preventScroll:true});
  });
  document.addEventListener('input',event=>{if(event.target.id==='v-new')refreshStage()});
  document.addEventListener('keydown',event=>{
    if(event.ctrlKey||event.metaKey||event.altKey||event.shiftKey||$('#modal[open]'))return;
    if(event.target.matches('.v-bin')){
      const cells=[...document.querySelectorAll('.v-bin:enabled')],index=cells.indexOf(event.target);
      const move={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:cells.length-1}[event.key];
      if(move!=null){
        event.preventDefault();
        if(cells[move]){
          for(const cell of cells)cell.tabIndex=cell===cells[move]?0:-1;
          cells[move].focus();
        }
      }
      return;
    }
    if(!event.target.matches('.v-queue'))return;
    if(event.key==='Enter'){event.preventDefault();$('#v-current [data-act="inspect"]')?.click();return}
    const index={ArrowDown:cursor+1,ArrowUp:cursor-1,Home:0,End:queue.length-1}[event.key];
    if(index!=null){event.preventDefault();setCursor(index)}
  });
  function mount(tools){
    ({t,esc,icon,displayDate,clock,duration,sourceLine,popup,close,toast}=tools);
    if(!sessions.length){group();indexSession()}
    paint();
  }
  return Object.freeze({mount});
})();
