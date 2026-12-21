'use strict';
// A short-lived search sheet. Keep only the current page, plus a small
// backward cursor stack. Source jumps discard snippets before changing views.
window.createArchiveSearch=({modal,call,t,esc,icon,popup,displayDate,clock,withMs,session,jump})=>{
  const $=selector=>modal.querySelector(selector);
  const pageSize=20,slices=16;
  let view=null,back=null,timer=null;
  const control=(act,label,cls='link',extra='')=>'<button type="button" class="'+cls+'" data-find="'+act+'" '+extra+'>'+label+'</button>';
  const validPath=p=>Array.isArray(p)&&p.length>0&&p.length<=6&&p.every(s=>typeof s==='string'&&s.trim()&&s.length<=80);
  const validKey=k=>Array.isArray(k)&&k.length===3&&Number.isSafeInteger(k[0])&&typeof k[1]==='string'&&Number.isSafeInteger(k[2]);
  const keyOf=r=>[r.startedAt,r.sessionId,r.offsetMs];
  const earlier=(a,b)=>a[0]!==b[0]?a[0]<b[0]:a[1]!==b[1]?a[1]<b[1]:a[2]<b[2];
  const localDate=d=>[d.getFullYear(),String(d.getMonth()+1).padStart(2,'0'),String(d.getDate()).padStart(2,'0')].join('-');
  const beginDate=value=>new Date(value+'T00:00:00');
  const expired=()=>t('ייתכן שהקטע השתנה או הוסר. חפשו שוב.','An excerpt changed or disappeared. Search again.');
  const offline=()=>t('לא ניתן להשלים את החיפוש במכשיר. נסו שוב.','On-device search could not finish. Try again.');
  function stop(){
    cancelAnimationFrame(timer);
    timer=null;
    if(view)view.running=false;
  }
  function dismiss(){
    stop();view=null;
    modal.classList.remove('archive-finder');
  }
  function clear(message=''){
    stop();
    view.entries=[];view.pages=[];view.next=null;view.scanned=0;view.options=null;
    $('#find-state').textContent=message;
    $('#find-results').replaceChildren();
    $('#find-results').setAttribute('aria-busy','false');
    $('#find-pages').replaceChildren();
  }
  function dateName(){
    const value=$('#find-day').value;
    $('#find-dates').textContent=value?displayDate(+beginDate(value)):t('כל התאריכים','All dates');
    const now=new Date(),today=localDate(now);
    now.setDate(now.getDate()-1);
    for(const [key,date] of [['today',today],['yesterday',localDate(now)],['all','']]){
      $('[data-find='+key+']').setAttribute('aria-pressed',String(date===value));
    }
  }
  function selected(){
    const path=view.topic;
    $('#find-branch').innerHTML=!path.length?'':control('clear-topic',icon('close')+'<bdi>'+esc(path.join(' / '))+'</bdi>','chip active',
      'aria-label="'+esc(t('הסרת נושא','Remove topic')+' '+path.join(' / '))+'"');
  }
  function open({q='',date='',topic=[],pages=[],target=''}={}){
    dismiss();back=null;
    view={topic,pages,entries:[],next:null,target};
    popup('archive-search',t('חיפוש בהקלטות','Search recordings'),
      '<small>'+t('בתמלילים במכשיר בלבד · לפי הזמן המקומי','On-device transcripts only · local time')+'</small>'+
      '<form id="find-form" autocomplete="off"><div class="find-line"><input id="find-text" type="search" dir="auto" maxlength="120" autocorrect="off" spellcheck="false" autocomplete="off" autocapitalize="off" enterkeyhint="search" aria-label="'+
        t('מילים מהתמליל','Transcript words')+'" placeholder="'+t('מילים בשיחה','Find words')+'">'+
      '<button class="primary" type="submit">'+icon('search')+t('חיפוש','Search')+'</button></div>'+
      '<div class="find-options"><span id="find-dates" hidden></span>'+
        '<input id="find-day" type="date" dir="ltr" min="1970-01-01" max="2099-12-31" aria-describedby="find-dates" aria-label="'+t('בחירת תאריך מקומי','Choose local date')+'">'+
      control('topics',icon('layers')+t('נושאים','Topics'),'soft','aria-expanded="false" aria-controls="find-topics"')+'</div>'+
      '<div class="actions">'+control('today',t('היום','Today'))+control('yesterday',t('אתמול','Yesterday'))+
        control('all',t('כל התאריכים','All dates'))+control('reset',t('איפוס','Reset'))+'</div>'+
      '<div id="find-branch"></div></form><section id="find-topics" hidden></section>'+
      '<div id="find-state" tabindex="-1" role="status"></div><div id="find-results"></div><div class="actions" id="find-pages"></div>');
    modal.classList.add('archive-finder');
    $('#find-text').value=q;$('#find-day').value=date;
    dateName();selected();
    if(target)search(true);else $('#find-text').focus();
  }
  function hideTopics(){
    $('#find-topics').hidden=true;
    $('#find-topics').replaceChildren();
    $('[data-find=topics]').setAttribute('aria-expanded','false');
    view.choices=[];
  }
  function showTopics(after=null){
    if(!after)view.topicPages=[];
    const box=$('#find-topics');
    const r=call('archiveSearch',{mode:'topics',...(after?{after}:{})},true);
    box.hidden=false;
    $('[data-find=topics]').setAttribute('aria-expanded','true');
    if(!r.ok||!Array.isArray(r.paths)||r.paths.length>12||!r.paths.every(validPath)||
       (r.more&&(!validPath(r.next?.path)||typeof r.next.sessionId!=='string'))){box.textContent=offline();return}
    view.choices=r.paths;
    view.topicNext=r.more?r.next:null;
    const nodes=r.paths.map((path,i)=>'<div>'+path.map((label,j)=>
      control('path','<bdi>'+esc(label)+'</bdi>','link','data-row="'+i+'" data-level="'+j+'" aria-label="'+
        esc(path.slice(0,j+1).join(' / '))+'"')).join('<span aria-hidden="true"> / </span>')+'</div>').join('');
    box.innerHTML='<small>'+t('כל התאריכים · בחירת נושא תכלול גם את ענפיו.','All dates · choose any level to include its subtopics.')+'</small>'+
      (nodes||(!r.more?t('אין נושאים נוספים.','No more topics.'):'') )+
      '<div class="actions">'+(view.topicPages.length?control('prev-topics',t('נושאים קודמים','Previous topics')):'')+
      (r.more?control('next-topics',t('עוד נושאים','More topics')):'')+control('done',t('סגירה','Close'))+'</div>';
    box.querySelector('button')?.focus();
  }
  function notice(){
    const {entries,scanned,running,next,pages,stopped}=view;
    const partial=running||stopped||!!next,n=entries.length;
    const result=n?n+' '+t('התאמות בעמוד','matches on page'):
      partial?t('עדיין לא נמצאו התאמות','No matches yet'):pages.length?t('אין התאמות נוספות','No further matches'):
      t('לא נמצאו התאמות בתמלילים','No matching transcript excerpts');
    const extent=running?t('החיפוש נמשך','Searching'):stopped?t('החיפוש נעצר','Search stopped'):partial?t('נותרו קטעים מוקדמים יותר לבדיקה','Earlier excerpts remain to search'):t('החיפוש הושלם','Search complete');
    $('#find-results').setAttribute('aria-busy',String(running));
    $('#find-state').textContent=result+' · '+extent+' · '+scanned+' '+t('נבדקו בעמוד','checked on page');
    $('#find-pages').innerHTML=(running?control('stop',t('עצירת חיפוש','Stop search'),'soft'):
      (pages.length?control('prev',t('חזרה לעמוד הקודם','Previous page'),'soft'):'')+
      (stopped?control('resume',t('המשך חיפוש','Resume search'),'soft'):next?control('next',t('חיפוש בקטעים קודמים','Search earlier excerpts'),'soft'):''));
  }
  function append(r,recording){
    const rows=view.entries;
    const previous=rows.at(-1),day=localDate(new Date(r.startedAt));
    const newDay=!previous||day!==previous.day;
    const date=newDay?'<h3>'+esc(displayDate(r.startedAt))+'</h3>':'';
    const start=recording.startedAt;
    const origin=newDay||previous.sessionId!==r.sessionId?'<small class="find-session">'+icon('waveform')+
      t('הקלטה מ־','Recorded ')+'<bdi>'+esc(displayDate(start,{day:'numeric',month:'short'}))+' · '+clock(start)+'</bdi></small>':'';
    const i=rows.length;
    const {sessionId,id,startedAt,offsetMs,revision,snippet,match}=r;
    rows.push({sessionId,id,startedAt,offsetMs,revision,day});
    const length=view.options.q.length;
    const words=length?esc(snippet.slice(0,match))+'<mark>'+esc(snippet.slice(match,match+length))+'</mark>'+esc(snippet.slice(match+length)):esc(snippet);
    const path=r.path?'<span class="find-path">'+(r.stale?t('סיווג קודם','Earlier category'):r.manual?t('סיווג ידני','User category'):t('סיווג מוצע','Suggested category'))+
      ' · <bdi>'+esc(r.path.join(' / '))+'</bdi></span>':'';
    const source=r.verified?t('תמליל מאומת','Verified transcript'):revision?t('גרסה ערוכה · לא מאומתת','Edited · unverified'):t('תמלול משוער','Transcript hypothesis');
    const at=clock(startedAt)+':'+String(new Date(startedAt).getSeconds()).padStart(2,'0');
    const content='<span class="find-meta"><bdi>'+at+'</bdi><bdi dir="ltr">+'+withMs(offsetMs)+'</bdi></span>'+
      '<span class="source-label" data-wording="'+(r.verified?'checked':'draft')+'">'+icon(r.verified?'check':'transcript')+source+'</span><span dir="auto" class="find-snippet">'+
      (r.head?'…':'')+(words||t('ללא תמלול','No transcript'))+(r.tail?'…':'')+'</span>'+path+
      '<span class="find-jump">'+t('פתיחת המקור','Open source')+icon(document.documentElement.dir==='rtl'?'back':'next')+'</span>';
    $('#find-results').insertAdjacentHTML('beforeend',date+origin+control('open',content,'find-hit','data-row="'+i+'"'));
  }
  function scan(){
    timer=null;
    if(!view?.running||!modal.open||document.hidden)return;
    const {options,entries,next}=view;
    const allowance=pageSize-entries.length;
    const r=call('archiveSearch',{...options,mode:'hits',limit:allowance,...(next?{after:next}:{})},true);
    if(!r.ok||!Array.isArray(r.items)||typeof r.more!=='boolean'||r.items.length>allowance||
       !Number.isInteger(r.scanned)||r.scanned<r.items.length||r.scanned>256||
       (r.more&&(!r.scanned||!validKey(r.next)||next&&!earlier(r.next,next)))){clear(offline());return}
    let last=next;
    for(const item of r.items){
      if(!item){clear(offline());return}
      const key=keyOf(item);
      if(!validKey(key)||last&&!earlier(key,last)||key[0]<options.from||key[0]>=options.to||
         typeof item.id!=='string'||!Number.isSafeInteger(item.revision)||typeof item.verified!=='boolean'||
         typeof item.snippet!=='string'||item.snippet.length>200||!Number.isInteger(item.match)||item.match<0||
         item.match+options.q.length>item.snippet.length||item.path&&!validPath(item.path)){clear(offline());return}
      const s=session(item.sessionId);
      if(!s){clear(expired());return}
      append(item,s);
      last=key;
    }
    view.scanned+=r.scanned;
    view.next=r.more?r.next:null;
    view.running=r.more&&entries.length<pageSize&&++view.steps<slices;
    const finished=!view.running,focus=$('#find-pages').contains(document.activeElement);
    // Keep the Stop button mounted through the scan. Replacing it while the
    // user is pressing it can lose a touch and interrupt keyboard navigation.
    if(finished)notice();
    if(finished&&focus)($('#find-pages button')||$('#find-state')).focus({preventScroll:true});
    if(!finished)timer=requestAnimationFrame(scan);
    else if(view.target){
      const index=entries.findIndex(v=>v.id===view.target);
      view.target='';
      if(index>=0)$('[data-find=open][data-row="'+index+'"]').focus();
      else $('#find-state').textContent=expired();
    }
  }
  function search(resume=false){
    if(!view||document.hidden)return;
    const pages=resume?view.pages:[],target=resume?view.target:'';
    hideTopics();clear();
    const date=$('#find-day').value,q=$('#find-text').value.trim();
    if(!$('#find-day').checkValidity()||q.length>120){
      clear(t('בדקו את התאריך והזינו עד 120 תווים.','Check the date and use up to 120 characters.'));return;
    }
    const day=date?beginDate(date):null;
    const from=date?+day:0,to=date?+new Date(day.getFullYear(),day.getMonth(),day.getDate()+1):4102444800000;
    const options={from,to,q,...(view.topic.length?{topic:view.topic}:{})};
    Object.assign(view,{pages,target,options,next:pages.at(-1)||null,running:true,stopped:false,steps:0});
    notice();
    $('#find-state').focus({preventScroll:true});
    modal.scrollTop=0;
    timer=requestAnimationFrame(scan);
  }
  function choose(i){
    const row=view.entries[i];
    if(!row)return;
    const {id,sessionId,startedAt,offsetMs,revision}=row;
    const result=call('archiveSearch',{mode:'resolve',id,sessionId,startedAt,offsetMs,revision},true);
    if(!session(sessionId)||result.ok!==true||result.valid!==true){clear(expired());$('#find-state').focus();return}
    back={q:view.options.q,date:$('#find-day').value,topic:view.topic,pages:view.pages,target:id,sessionId};
    dismiss();jump(row);
  }
  modal.addEventListener('submit',e=>{
    if(!view||e.target.id!=='find-form')return;
    e.preventDefault();e.stopImmediatePropagation();
    search();
  });
  modal.addEventListener('input',e=>{
    if(!view||!e.target.closest('#find-form'))return;
    hideTopics();clear();dateName();
  });
  modal.addEventListener('click',e=>{
    const button=e.target.closest('[data-find]');
    if(!view||!button)return;
    e.preventDefault();e.stopPropagation();
    const act=button.dataset.find,index=Number(button.dataset.row);
    switch(act){
      case 'reset':
        $('#find-text').value='';view.topic=[];selected();
        $('#find-day').value='';dateName();hideTopics();clear();$('#find-text').focus();break;
      case 'today':case 'yesterday':case 'all':{
        const d=new Date();
        if(act==='yesterday')d.setDate(d.getDate()-1);
        $('#find-day').value=act==='all'?'':localDate(d);
        dateName();search();break;
      }
      case 'topics':
        if(!$('#find-topics').hidden)hideTopics();
        else {clear();showTopics()}
        break;
      case 'next-topics':
        view.topicPages.push(view.topicNext);
        if(view.topicPages.length>32)view.topicPages.shift();
        showTopics(view.topicNext);break;
      case 'prev-topics':
        view.topicPages.pop();showTopics(view.topicPages.at(-1));break;
      case 'done':hideTopics();$('[data-find=topics]').focus();break;
      case 'path':
        view.topic=view.choices[index].slice(0,Number(button.dataset.level)+1);selected();search();break;
      case 'clear-topic':view.topic=[];selected();search();break;
      case 'open':choose(index);break;
      case 'stop':stop();view.stopped=true;notice();$('#find-state').focus();break;
      case 'resume':
        view.stopped=false;view.running=true;notice();$('#find-state').focus();timer=requestAnimationFrame(scan);break;
      case 'prev':view.pages.pop();search(true);break;
      case 'next':
        view.pages.push(view.next);
        if(view.pages.length>32)view.pages.shift();
        search(true);break;
    }
  });
  return {
    open,dismiss,
    active:()=>!!view,
    forget:()=>{back=null},
    returnable:()=>!!back,
    restore:()=>{if(back)open(back)},
    catalog:()=>{
      if(view?.entries.some(row=>!session(row.sessionId)))clear(expired());
      if(back&&!session(back.sessionId))back=null;
    }
  };
};
