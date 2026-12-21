'use strict';
// The native state machine owns the file grant and the temporary restore.
// This controller retains only the current preview token in the dialog.
window.createTimelineRestore=({call,modal,t,esc,icon,button,displayDate,clock,duration,size,popup,close,toast,refresh,busy})=>{
  const days=[0,1,7,30,90];
  const states=()=>({
    idle:t('שחזור הקלטה','Restore a recording'),
    choosing:t('בחירת קובץ','Choose a file'),
    checking:t('בדיקת ציר הזמן','Checking the timeline'),
    preview:t('בדיקה לפני שחזור','Review before restoring'),
    restoring:t('שחזור ובדיקת שמע','Restoring and checking audio'),
    cancelling:t('ביטול השחזור','Cancelling restore'),
    completed:t('ההקלטה שוחזרה','Recording restored'),
    cancelled:t('השחזור בוטל','Restore cancelled'),
    failed:t('השחזור נכשל','Restore failed')
  });
  const error=code=>({
    format:t('המקור פגום, חסר או לא נתמך. בדקו שהייצוא שלם או שנבחרה תיקיית גיבוי של הקלטה אחת.','Corrupt, incomplete or unsupported source. Check the export or choose a backup folder for one recording.'),
    duplicate:t('הקלטה מהמקור הזה כבר נמצאת בארכיון. היא לא תוחלף.','This source already exists in your library. It will not be overwritten.'),
    storage:t('אין מספיק מקום. פנו מקום במכשיר ופתחו שוב את המקור.','Not enough space. Free some storage and reopen the source.'),
    unavailable:t('המקור אינו זמין. בדקו את הגישה אליו ונסו שוב.','The source is unavailable. Check access and try again.'),
    changed:t('המקור או התצוגה המקדימה השתנו. פתחו שוב את המקור ובדקו את הפרטים.','The source or preview changed. Reopen the source and review the details.'),
    recording:t('ההקלטה מקבלת עדיפות. אפשר לשחזר קובץ בסיום ההקלטה.','Recording takes priority. Restore after recording ends.'),
    busy:t('שחזור אחר כבר מתבצע.','Another restore is in progress.'),
    consent:t('נדרש אישור מפורש לשחזור.','Explicit confirmation is required to restore.'),
    interrupted:t('השחזור נקטע. פתחו שוב את המקור כדי לנסות מחדש.','Restore interrupted. Reopen the source to try again.')
  })[code]||t('לא ניתן להשלים את השחזור. נסו שוב.','Unable to complete the restore. Please try again.');
  const read=()=>{
    const s=call('restoreStatus',{},true);
    return s.ok&&Object.prototype.hasOwnProperty.call(states(),s.state)?s:null;
  };
  const stamp=ms=>Number.isFinite(ms)&&Math.abs(ms)<=8640000000000000?
    esc(displayDate(ms))+' <bdi>'+clock(ms)+'</bdi>':'—';
  const warning=()=>t('המקור והזמנים לא אומתו','Source and timing unverified');
  const folder=s=>s.sourceType==='folder';
  const endReceipt=s=>folder(s)&&s.hasEndReceipt===true;
  const needsAcknowledgement=s=>folder(s)&&!endReceipt(s);
  const endLabel=s=>endReceipt(s)?t('תואם לרשומת הסיום של המקליט','Matches the recorder’s end receipt'):
    t('ייתכן שסוף ההקלטה חסר','The end of the recording may be missing');
  const title=s=>folder(s)&&s.state==='choosing'?t('בחירת תיקיית הקלטה','Choose a recording folder'):
    folder(s)&&s.state==='checking'?t('בדיקת רשומות הגיבוי','Checking backup receipts'):states()[s.state];
  const manual=()=>t('אפשר לתמלל במכשיר או לייצא ידנית בתפריט הניהול. הקלטות ששוחזרו מוחרגות מגיבוי אוטומטי לתיקייה.',
    'Use Manage to transcribe on the phone or export manually. Restored recordings are excluded from automatic folder backup.');
  function provenance(s,details=false){
    if(s?.origin!=='timeline')return '';
    const label=folder(s)?t('שוחזר מתיקיית גיבוי','Restored from backup folder'):t('שוחזר מקובץ ZIP','Restored from ZIP');
    return '<aside class="restore-origin"><strong>'+label+'</strong> · '+stamp(s.importedAt)+
      '<small>'+(folder(s)?endLabel(s)+' · ':'')+warning()+'</small>'+(details?'<p>'+manual()+'</p>':'')+'</aside>';
  }
  function panel(s=read()){
    if(!s)return '';
    const idle=s.state==='idle';
    return '<div id="restore-panel" class="restore-panel" data-step="'+s.state+'">'+button('restoreArchive',icon('download')+
      title(s)+(idle?'':' · '+t('פתיחה','Open')),idle?'soft':'primary',idle&&busy()?'disabled':'')+
      (idle&&busy()?'<small>'+error('recording')+'</small>':'')+'</div>';
  }
  const action=(key,text,style='soft',disabled=false)=>'<button type="button" class="'+style+'" data-restore="'+key+'"'+(disabled?' disabled':'')+'>'+text+'</button>';
  const cancel=()=>action('cancel',t('ביטול שחזור','Cancel restore'));
  const lowSpace=s=>!Number.isFinite(s.requiredBytes)||!Number.isFinite(s.freeBytes)||s.freeBytes<s.requiredBytes;
  const enabled=s=>!!s.previewId&&!lowSpace(s)&&!busy();
  function preview(s,choice){
    const detail=(key,value)=>'<dt>'+key+'</dt><dd>'+value+'</dd>';
    const keep=days.includes(choice)?choice:days.includes(s.retentionDays)?s.retentionDays:0;
    return '<strong class="notice">'+warning()+'</strong><dl class="restore-facts">'+
      detail(t('התחלה','Start'),stamp(s.startedAt))+detail(t('סיום','End'),stamp(s.endedAt))+
      detail(t('משך השמע','Audio duration'),'<bdi>'+duration(s.durationMs)+'</bdi>')+
      detail(t('מקטעים','Segments'),Number(s.totalSegments))+
      detail(t('גודל השמע','Audio size'),'<bdi>'+size(s.totalBytes)+'</bdi>')+
      (folder(s)?detail(t('קובצי שמע ללא רשומה שידולגו','Unreferenced audio skipped'),Number(s.unreferencedAudio||0))+
        detail(t('רשומות כפולות','Duplicate receipts'),Number(s.duplicateReceipts||0)):'')+
      (folder(s)&&Number.isSafeInteger(s.partialReceiptRetries)&&s.partialReceiptRetries>0?
        detail(t('רשומות קטועות שתואמות לניסיון חוזר','Truncated receipts matched to retries'),s.partialReceiptRetries):'')+
      detail(t('מקום נדרש כולל רזרבה','Required incl. reserve'),'<bdi>'+size(s.requiredBytes)+'</bdi>')+
      detail(t('מקום פנוי','Available storage'),'<bdi>'+size(s.freeBytes)+'</bdi>')+'</dl>'+
      '<label>'+t('שמירה מרגע הייבוא','Keep from import date')+
      '<select id="restore-days">'+days.map(d=>'<option value="'+d+'"'+(d===keep?' selected':'')+'>'+
        (d?d+' '+(d===1?t('יום','day'):t('ימים','days')):t('עד למחיקה','Until deleted'))+'</option>').join('')+'</select></label>'+
      (folder(s)?'<p>'+t('נבדקו רשומות הגיבוי בלבד. בעת השחזור נבדוק את השמע מול הרשומות ונאחד כפילויות זהות.',
        'Only backup receipts have been inspected. Audio will be checked against the receipts and identical duplicates combined during restore.')+'</p>'+
        (endReceipt(s)?'<p class="end-receipt">'+endLabel(s)+'</p>':
        '<label class="check restore-consent"><input type="checkbox" id="restore-partial" required><span>'+
        t('ידוע לי שגם אם כל המקטעים רצופים, ייתכן שסוף ההקלטה חסר.',
          'I understand the end of the recording may be missing even if all segments are consecutive.')+'</span></label>'):
        '<p>'+t('נבדק ציר הזמן בלבד. קובץ השמע ייבדק בעת השחזור.','Only the timeline has been inspected. Audio will be checked during restore.')+'</p>')+
      (enabled(s)?'':'<p role="alert">'+error(busy()?'recording':lowSpace(s)?'storage':'changed')+'</p>')+
      '<div class="actions">'+action('confirm',t('אישור ושחזור','Confirm restore'),'primary',!enabled(s)||needsAcknowledgement(s))+
      cancel()+action('recheck',t('בדיקה חוזרת','Recheck'))+'</div>';
  }
  const progress=s=>{
    const total=Number(s.totalSegments)||0,done=Number(s.segments)||0;
    return '<div role="status"><progress dir="ltr" aria-label="'+title(s)+'" '+
      (total?'max="'+total+'" value="'+done+'"':'')+'></progress>'+
      (total?'<span>'+t('מקטעים','Segments')+' · <bdi>'+done+' / '+total+' · '+size(s.writtenBytes||0)+'</bdi></span>':'')+'</div>';
  };
  function content(s,choice){
    switch(s.state){
      case 'idle':
        return '<p>'+t('גישת קריאה בלבד למקור שתבחרו. לפני שמירה במכשיר נציג פרטים לאישורכם.',
          'Grant read-only access to the selected source. Review its details before saving a copy on this device.')+'</p>'+
          '<div class="restore-pick">'+action('choose',t('בחירת ZIP','Choose ZIP'),'soft',busy())+
          '<span>'+t('ייצוא שמע וציר זמן מאטלס','Atlas audio + timeline export')+'</span></div>'+
          (s.folderSupported===true?'<div class="restore-pick">'+action('folder',t('בחירת תיקייה','Choose folder'),'soft',busy())+
            '<span>'+t('תיקיית גיבוי של הקלטה אחת בתוך','One recording folder inside')+' <bdi>ChronicleAtlas-v1</bdi></span></div>':'')+
          '<p>'+t('הקלטות קיימות לא יוחלפו. תמלול לא יתחיל אוטומטית.','Existing recordings stay intact. Transcription will not start automatically.')+' '+manual()+'</p>'+
          button('close',t('ביטול','Cancel'),'soft');
      case 'choosing':
        return '<p role="status">'+t('סגרו את בורר הקבצים כדי לבטל.','Go back in the file picker to cancel.')+'</p>';
      case 'preview':return preview(s,choice);
      case 'checking':case 'restoring':case 'cancelling':
        return '<div id="restore-progress">'+progress(s)+'</div>'+
          '<p>'+t('אפשר לסגור את החלון ולחזור לארכיון. התחלת הקלטה תפסיק את השחזור.','You can close this window and return to Library. Starting a recording interrupts the restore.')+'</p>'+
          (s.state==='cancelling'?'':cancel());
      default:
        return '<p role="status">'+(s.state==='completed'?(folder(s)?endLabel(s)+' · ':'')+warning()+'. '+manual():s.state==='failed'?
          error(s.errorCode):t('השחזור הופסק.','The restore stopped.'))+'</p>'+
          action('dismiss',t('סיום','Done'),'primary');
    }
  }
  const sheet=()=>modal.querySelector('.restore-sheet');
  const samePreview=(view,s)=>view.dataset.preview===s.previewId&&view.dataset.source===(s.sourceType||'zip')&&
    view.dataset.receipt===String(endReceipt(s));
  function show(s,choice){
    if(!s){toast(error());return}
    popup('restore',title(s),'<section class="restore-sheet">'+content(s,choice)+'</section>');
    const view=sheet();
    view.dataset.step=s.state;
    view.dataset.preview=s.previewId||'';
    view.dataset.source=s.sourceType||'zip';
    view.dataset.receipt=String(endReceipt(s));
    view.dataset.ready=String(enabled(s));
    const heading=modal.querySelector('#dialog-title');
    heading.tabIndex=-1;
    heading.focus({preventScroll:true});
  }
  function update(){
    const current=sheet(),panelNode=document.getElementById('restore-panel');
    if(!current&&!panelNode)return;
    const s=read();
    if(!s)return;
    if(panelNode&&panelNode.dataset.step!==s.state){
      const focused=panelNode.contains(document.activeElement);
      panelNode.outerHTML=panel(s);
      if(focused)document.querySelector('#restore-panel button')?.focus({preventScroll:true});
    }
    if(!current)return;
    if(s.state===current.dataset.step){
      const region=current.querySelector('#restore-progress');
      if(region)region.innerHTML=progress(s);
      if(s.state!=='preview'||samePreview(current,s)&&current.dataset.ready===String(enabled(s)))return;
    }
    show(s,s.previewId===current.dataset.preview?Number(current.querySelector('#restore-days')?.value):undefined);
  }
  modal.addEventListener('change',e=>{
    if(e.target.id!=='restore-partial')return;
    const view=sheet();
    view.querySelector('[data-restore="confirm"]').disabled=!e.target.checked||view.dataset.ready!=='true';
  });
  modal.addEventListener('click',e=>{
    const target=e.target.closest('[data-restore]'),view=sheet();
    if(!target||!view?.contains(target)||target.disabled)return;
    const kind=target.dataset.restore,s=read();
    if(!s){toast(error());return}
    if(view.dataset.step!==s.state||s.state==='preview'&&!samePreview(view,s)){
      show(s);toast(error('changed'));return;
    }
    let result;
    if(kind==='choose'&&s.state==='idle'&&!busy())result=call('restoreTimeline',{consent:true},true);
    if(kind==='folder'&&s.state==='idle'&&s.folderSupported===true&&!busy())result=call('restoreFolder',{consent:true},true);
    if(kind==='cancel'&&['checking','restoring','preview'].includes(s.state))result=call('cancelRestore',{},true);
    if(s.state==='preview'&&(kind==='confirm'||kind==='recheck')){
      const retentionDays=Number(view.querySelector('#restore-days').value);
      if(kind==='recheck'||!enabled(s)||!days.includes(retentionDays)){show(s,retentionDays);return}
      const request={consent:true,previewId:s.previewId,retentionDays};
      if(needsAcknowledgement(s)){
        if(!view.querySelector('#restore-partial')?.checked){toast(error('consent'));return}
        request.acceptPartial=true;
      }
      result=call('confirmRestore',request,true);
    }
    if(kind==='dismiss'&&['completed','cancelled','failed'].includes(s.state)){
      result=call('dismissRestore',{},true);
      if(result.ok){close();refresh(true);return}
    }
    if(!result?.ok){toast(error(result?.errorCode));return}
    update();
  });
  return {panel,open:()=>show(read()),update,provenance};
};
