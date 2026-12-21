'use strict';
// Android only. One recording, one anonymous label, and an explicit immutable row selection.
window.createSessionNames=function({call,modal,t,esc,icon,displayDate,clock,popup,close,toast,refresh}){
  const $=selector=>modal.querySelector(selector);
  const anonymous=/^S[0-9]{3,6}$/;
  const maxRows=50,limit=25;
  let recording=null,speaker='',name='',offset=0,total=0,more=false,rows=[],selection=new Map(),preview=null,clip=null;
  const button=(act,text,cls='soft',attrs='')=>'<button type="button" class="'+cls+'" data-name="'+act+'" '+attrs+'>'+text+'</button>';
  const validName=value=>value.length>0&&value.length<=80&&!anonymous.test(value.toUpperCase())&&
    value.toLowerCase()!=='unknown'&&!/[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]/.test(value);
  function validRow(row,showBlocked=false){
    return row&&typeof row.id==='string'&&row.id.startsWith(recording.id+'@')&&row.sessionId===recording.id&&
      (row.speaker===speaker||showBlocked&&row.eligible===false&&typeof row.speaker==='string')&&
      Number.isSafeInteger(row.startedAt)&&Number.isSafeInteger(row.revision??0)&&typeof row.text==='string';
  }
  const eligible=row=>row.eligible===true&&!row.verified&&!row.overlap&&(row.revision??0)===0&&
    !['unconfirmed','overlap','boundary','insufficient','user_label'].includes(row.attribution);
  const stamp=at=>clock(at)+':'+String(new Date(at).getSeconds()).padStart(2,'0');
  const sessionCaption=()=>'<small class="name-caption">'+t('הקלטה','Recording')+' · '+displayDate(recording.startedAt)+' · <bdi>'+clock(recording.startedAt)+'</bdi>'+
    (speaker?' · <bdi>'+esc(speaker)+'</bdi>':'')+'</small>';
  const scope=()=>'<p class="name-scope">'+t(
    'השם יחול רק על הקטעים שייבחרו בהקלטה זו. תוויות הקול האוטומטיות של המילים נשארות השערות. השינוי אינו מאמת את התמליל ואינו משפיע על הקלטות בעתיד.',
    'Only selected excerpts in this recording will change. Automatic word labels remain estimates. Naming a voice does not verify the transcript or affect future recordings.')+'</p>';
  function stopClip(){
    if(!clip)return;
    clearTimeout(clip.timer);
    if(clip.button.isConnected){
      clip.button.innerHTML=icon('play');
      clip.button.setAttribute('aria-pressed','false');
    }
    clip=null;
    call('pausePlayback',{},true);
  }
  function dismiss(){
    stopClip();
    recording=null;speaker='';name='';offset=0;total=0;more=false;rows=[];selection.clear();preview=null;
    modal.classList.remove('name-sheet');
  }
  function show(step,title,content){
    stopClip();
    modal.classList.add('name-sheet');
    popup('name-'+step,title,content);
    const heading=$('#dialog-title');
    heading.tabIndex=-1;heading.focus({preventScroll:true});
  }
  function stale(message){
    if(!recording)return;
    rows=[];selection.clear();preview=null;
    show('stale',t('נדרשת בדיקה מחדש','Review needed again'),sessionCaption()+
      '<p role="alert">'+esc(message||t('הנתונים השתנו או שאינם זמינים. פתחו את הרשימה מחדש לפני שינוי שמות.',
        'Source data changed or is unavailable. Reopen the list before assigning a name.'))+'</p>'+
      button('reload',t('פתיחה מחדש','Reopen'),'primary'));
  }
  function idle(){
    const state=call('state',{},true);
    if(!state.ok||state.status!=='idle'){
      stale(t('יש לסיים את ההקלטה הפעילה לפני שיוך שמות.','Finish the active recording before naming voices.'));
      return false;
    }
    return true;
  }
  function open(session){
    dismiss();
    if(!session)return;
    recording=session;
    if(!idle())return;
    const result=call('sessionSpeakers',{sessionId:session.id},true);
    if(!result.ok||!Array.isArray(result.items)){stale();return}
    const choices=result.items.filter(item=>anonymous.test(item.speaker)&&Number.isInteger(item.total)&&Number.isInteger(item.eligible));
    show('list',t('מתן שם לקול','Name a voice'),sessionCaption()+scope()+
      '<div class="name-list">'+choices.map(item=>button('choice',
        icon('voices')+'<strong><bdi>'+esc(item.speaker)+'</bdi></strong><span>'+t('זמינים לבחירה','Eligible')+' <bdi>'+item.eligible+' / '+item.total+'</bdi></span>',
        'soft','data-key="'+esc(item.speaker)+'"')).join('')+'</div>'+
      (!choices.length?'<p>'+t('אין בהקלטה תוויות קול ממוספרות.','No numbered voice labels in this recording.')+'</p>':''));
  }
  function page(start=0){
    stopClip();preview=null;
    if(!idle())return;
    const result=call('speakerRows',{sessionId:recording.id,speaker,offset:start,limit},true);
    if(!result.ok||!Array.isArray(result.items)||result.items.length>limit||
        !result.items.every(r=>validRow(r,true))||new Set(result.items.map(r=>r.id)).size!==result.items.length){stale();return}
    for(const r of result.items){
      const picked=selection.get(r.id);
      if(picked&&(!eligible(r)||picked.startedAt!==r.startedAt||picked.baseRevision!==(r.revision??0))){stale();return}
    }
    rows=result.items;offset=start;total=Number(result.total)||0;more=!!result.more;
    draw();
  }
  function reason(row){
    if(row.overlap||row.reason==='overlap')return t('דיבור חופף','Overlapping speech');
    if(row.verified||row.revision>0||row.reason==='reviewed')return t('כבר נערך או נבדק','Already edited or reviewed');
    if(row.reason==='conflict')return t('שיוך סותר','Conflicting labels');
    return t('שיוך לא ודאי','Uncertain attribution');
  }
  function excerpt(row,index,final=false){
    const can=eligible(row),checked=selection.has(row.id);
    const mark=final?'<b class="name-index">'+(index+1)+'</b>':
      '<input type="checkbox" data-name-row="'+index+'" '+(checked?'checked ':'')+(can?'':'disabled')+'>';
    const text='<span class="name-text"><bdi>'+stamp(row.startedAt)+'</bdi> · '+
      (row.reason==='reviewed'?t('נוסח שמור','Stored transcript'):t('תמלול משוער','Transcript hypothesis'))+
      (row.speaker===speaker?'':' · <bdi>'+esc(row.speaker)+'</bdi>')+
      '<span class="name-verbatim" dir="auto">'+esc(row.text)+'</span>'+
      (row.truncated?'<small>'+t('תצוגה חלקית של הקטע','Excerpt truncated for display')+'</small>':'')+
      (!final&&!can?'<small class="notice">'+reason(row)+'</small>':'')+'</span>';
    const listen=Number.isSafeInteger(row.offsetMs)&&row.offsetMs>=0&&row.endAt>row.startedAt?
      button('clip',icon('play'),'icon tiny','data-index="'+index+'" aria-pressed="false" aria-label="'+
        t('האזנה לקטע','Play excerpt')+' '+stamp(row.startedAt)+'"'):'';
    const type=final?'div':'label';
    return '<div class="name-line"><'+type+' class="name-row">'+mark+text+'</'+type+'>'+listen+'</div>';
  }
  function status(){
    const count=selection.size,remaining=maxRows-count;
    $('#name-selected').textContent=t('נבחרו','Selected')+' · '+count+' / '+maxRows;
    let available=0;
    for(const box of modal.querySelectorAll('[data-name-row]')){
      const row=rows[Number(box.dataset.nameRow)];
      box.checked=selection.has(row.id);
      box.disabled=!eligible(row)||(!box.checked&&!remaining);
      if(!box.checked&&eligible(row))available++;
    }
    $('[data-name="select"]').disabled=!available||available>remaining;
    $('[data-name="clear"]').disabled=!count;
    $('[data-name="preview"]').disabled=!count||!validName(name);
    $('#name-error').textContent=name&&!validName(name)?t(
      'יש לבחור שם שאינו מספר קול, unknown או תו בקרה.','Use a name without control characters. Numbered IDs and unknown are reserved.'):'';
  }
  function draw(){
    preview=null;
    const end=offset+rows.length;
    show('pick',t('בחירת קטעים','Choose excerpts'),sessionCaption()+
      '<label class="name-input">'+t('שם בהקלטה זו בלבד','Name for this recording only')+
      '<input id="name-label" dir="auto" maxlength="80" autocomplete="off" spellcheck="false" value="'+esc(name)+'" aria-describedby="name-error"></label>'+
      '<small class="notice" id="name-error" role="alert"></small>'+
      '<div class="actions">'+button('select',t('בחירת הזמינים בעמוד','Select eligible on page'),'link')+
      button('clear',t('ניקוי הבחירה','Clear selection'),'link')+'</div>'+
      '<div class="name-rows" role="group" aria-label="'+t('קטעים בהקלטה','Recording excerpts')+'">'+
      rows.map((r,i)=>excerpt(r,i)).join('')+
      (!rows.length?'<p>'+t('אין קטעים לבחירה.','No excerpts available.')+'</p>':'')+'</div>'+
      (offset||more?'<div class="paging">'+button('prev',t('הקודם','Previous'),'soft',!offset?'disabled':'')+
        '<bdi>'+(offset+1)+'–'+end+' / '+total+'</bdi>'+button('next',t('הבא','Next'),'soft',more?'':'disabled')+'</div>':'')+
      '<div class="actions"><span id="name-selected" role="status"></span>'+button('preview',t('תצוגה מקדימה','Preview changes'),'primary')+'</div>');
    status();
  }
  function select(row){
    if(eligible(row)&&selection.size<maxRows)selection.set(row.id,{id:row.id,baseRevision:row.revision??0,startedAt:row.startedAt});
  }
  function review(){
    stopClip();
    if(!selection.size||selection.size>maxRows||!validName(name)||!idle())return;
    const payload={sessionId:recording.id,speaker,label:name,rows:[...selection.values()]};
    const result=call('labelSpeaker',{...payload,apply:false},true);
    if(!result.ok||result.label!==name||!Array.isArray(result.items)||result.items.length!==selection.size||
      new Set(result.items.map(r=>r.id)).size!==selection.size||!result.items.every(r=>{
        const chosen=selection.get(r.id);
        return validRow(r)&&r.eligible!==false&&eligible({...r,eligible:true})&&chosen&&
          chosen.startedAt===r.startedAt&&chosen.baseRevision===(r.revision??0);
      })){stale();return}
    preview={payload,items:result.items};
    show('preview',t('אישור השיוך','Confirm name'),sessionCaption()+
      '<div class="name-proposal"><bdi>'+esc(speaker)+'</bdi>'+icon('next')+'<strong dir="auto">'+esc(name)+'</strong></div>'+
      '<strong>'+t('קטעים שיושפעו','Affected excerpts')+' · '+selection.size+'</strong>'+
      '<div class="name-rows" tabindex="0">'+result.items.map((r,i)=>excerpt(r,i,true)).join('')+'</div>'+
      scope()+'<div class="actions">'+button('back',t('שינוי הבחירה','Edit selection'),'soft')+
      button('apply',t('אישור השם','Apply name')+' · '+selection.size,'primary')+'</div>');
  }
  function apply(){
    stopClip();
    if(!preview||!idle())return;
    const {payload}=preview;preview=null;
    const result=call('labelSpeaker',{...payload,apply:true},true);
    if(!result.ok||result.count!==payload.rows.length){stale();return}
    close();refresh(true);
    toast(t('שם הקול עודכן בהקלטה זו בלבד.','Voice name updated in this recording only.'));
  }
  function audition(target){
    const again=clip?.button===target;
    stopClip();
    if(again||!idle())return;
    const row=(preview?.items||rows)[Number(target.dataset.index)];
    if(!row||!Number.isSafeInteger(row.offsetMs)||!(row.endAt>row.startedAt))return;
    if(!call('play',{id:recording.id,offsetMs:row.offsetMs}).ok)return;
    target.innerHTML=icon('pause');target.setAttribute('aria-pressed','true');
    clip={button:target,timer:setTimeout(stopClip,Math.min(15000,row.endAt-row.startedAt))};
  }
  modal.addEventListener('click',event=>{
    const target=event.target.closest('button[data-name]');
    if(!recording||!target||target.disabled)return;
    switch(target.dataset.name){
      case 'choice':speaker=target.dataset.key;if(anonymous.test(speaker))page();break;
      case 'select':rows.forEach(select);status();break;
      case 'clear':selection.clear();status();break;
      case 'prev':if(offset>0)page(Math.max(0,offset-limit));break;
      case 'next':if(more)page(offset+rows.length);break;
      case 'preview':review();break;
      case 'back':draw();break;
      case 'apply':apply();break;
      case 'clip':audition(target);break;
      case 'reload':open(recording);break;
    }
  });
  modal.addEventListener('input',event=>{
    if(recording&&event.target.id==='name-label'){name=event.target.value.trim();status()}
  });
  modal.addEventListener('change',event=>{
    const key=event.target.dataset.nameRow;
    if(!recording||key==null||preview)return;
    const row=rows[Number(key)];
    if(event.target.checked)select(row);else selection.delete(row.id);
    status();
  });
  function changed(id){
    if(recording&&(!id||recording.id===id))stale();
  }
  return {open,dismiss,changed};
};
