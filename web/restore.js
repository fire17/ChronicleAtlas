'use strict';
// The native state machine owns the file grant and the temporary restore.
// This controller retains only the current preview token in the dialog.
window.createTimelineRestore=({call,modal,t,esc,icon,button,displayDate,clock,duration,size,popup,close,toast,refresh,busy})=>{
  const days=[0,1,7,30,90];
  const states=()=>({
    idle:t('שחזור הקלטה מקובץ ZIP','Restore recording from ZIP'),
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
    format:t('הקובץ פגום או שהפורמט אינו נתמך. נדרש קובץ ZIP של שמע וציר זמן מאטלס.','Invalid or unsupported file. Use an Atlas audio + timeline ZIP.'),
    duplicate:t('הקלטה מהמקור הזה כבר נמצאת בארכיון. היא לא תוחלף.','This source already exists in your library. It will not be overwritten.'),
    storage:t('אין מספיק מקום. פנו מקום במכשיר ופתחו שוב את הקובץ.','Not enough space. Free some storage and reopen the file.'),
    unavailable:t('הקובץ אינו זמין. בדקו את הגישה אליו ונסו שוב.','The file is unavailable. Check access and try again.'),
    changed:t('הקובץ או התצוגה המקדימה השתנו. פתחו שוב את הקובץ ובדקו את הפרטים.','The file or preview changed. Reopen the file and review the details.'),
    recording:t('ההקלטה מקבלת עדיפות. אפשר לשחזר קובץ בסיום ההקלטה.','Recording takes priority. Restore after recording ends.'),
    busy:t('שחזור אחר כבר מתבצע.','Another restore is in progress.'),
    consent:t('נדרש אישור מפורש לשחזור.','Explicit confirmation is required to restore.'),
    interrupted:t('השחזור נקטע. פתחו שוב את הקובץ כדי לנסות מחדש.','Restore interrupted. Reopen the file to try again.')
  })[code]||t('לא ניתן להשלים את השחזור. נסו שוב.','Unable to complete the restore. Please try again.');
  const read=()=>{
    const s=call('restoreStatus',{},true);
    return s.ok&&Object.prototype.hasOwnProperty.call(states(),s.state)?s:null;
  };
  const stamp=ms=>Number.isFinite(ms)&&Math.abs(ms)<=8640000000000000?
    esc(displayDate(ms))+' · <bdi>'+clock(ms)+'</bdi>':'—';
  const warning=()=>t('המקור והזמנים לא אומתו','Source and timing unverified');
  const manual=()=>t('אפשר לתמלל במכשיר או לייצא ידנית בתפריט הניהול. הקלטות ששוחזרו מוחרגות מגיבוי אוטומטי לתיקייה.',
    'Use Manage to transcribe on the phone or export manually. Restored recordings are excluded from automatic folder backup.');
  function provenance(s,details=false){
    if(s?.origin!=='timeline')return '';
    return '<aside class="restore-origin"><strong>'+t('שוחזר מקובץ ZIP','Restored from ZIP')+'</strong> · '+stamp(s.importedAt)+
      '<small>'+warning()+'</small>'+(details?'<p>'+manual()+'</p>':'')+'</aside>';
  }
  function panel(s=read()){
    if(!s)return '';
    const idle=s.state==='idle';
    return '<div id="restore-panel" class="restore-panel" data-step="'+s.state+'">'+button('restoreArchive',icon('download')+
      states()[s.state]+(idle?'':' · '+t('פתיחה','Open')),idle?'soft':'primary',idle&&busy()?'disabled':'')+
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
      detail(t('מקום נדרש כולל רזרבה','Required incl. reserve'),'<bdi>'+size(s.requiredBytes)+'</bdi>')+
      detail(t('מקום פנוי','Available storage'),'<bdi>'+size(s.freeBytes)+'</bdi>')+'</dl>'+
      '<label>'+t('שמירה מרגע הייבוא','Keep from import date')+
      '<select id="restore-days">'+days.map(d=>'<option value="'+d+'"'+(d===keep?' selected':'')+'>'+
        (d?d+' '+(d===1?t('יום','day'):t('ימים','days')):t('עד למחיקה','Until deleted'))+'</option>').join('')+'</select></label>'+
      '<p>'+t('נבדק ציר הזמן בלבד. קובץ השמע ייבדק בעת השחזור.','Only the timeline has been inspected. Audio will be checked during restore.')+'</p>'+
      (enabled(s)?'':'<p role="alert">'+error(busy()?'recording':lowSpace(s)?'storage':'changed')+'</p>')+
      '<div class="actions">'+action('confirm',t('אישור ושחזור','Confirm restore'),'primary',!enabled(s))+
      cancel()+action('recheck',t('בדיקה חוזרת','Recheck'))+'</div>';
  }
  const progress=s=>{
    const total=Number(s.totalSegments)||0,done=Number(s.segments)||0;
    return '<div role="status"><progress dir="ltr" aria-label="'+states()[s.state]+'" '+
      (total?'max="'+total+'" value="'+done+'"':'')+'></progress>'+
      (total?'<span>'+t('מקטעים','Segments')+' · <bdi>'+done+' / '+total+' · '+size(s.writtenBytes||0)+'</bdi></span>':'')+'</div>';
  };
  function content(s,choice){
    switch(s.state){
      case 'idle':
        return '<p>'+t('בחרו ייצוא של אטלס הכולל שמע וציר זמן. תהיה גישת קריאה לקובץ הנבחר בלבד. נציג את הפרטים לפני יצירת עותק במכשיר.',
          'Choose an Atlas audio + timeline export. The app reads only the selected file. Review its details before saving a copy on this device.')+'</p>'+
          '<p>'+t('הקלטות קיימות לא יוחלפו. תמלול לא יתחיל אוטומטית.','Existing recordings stay intact. Transcription will not start automatically.')+' '+manual()+'</p>'+
          '<div class="actions">'+action('choose',t('בחירת ZIP','Choose ZIP'),'primary',busy())+
          button('close',t('ביטול','Cancel'),'soft')+'</div>';
      case 'choosing':
        return '<p role="status">'+t('סגרו את בורר הקבצים כדי לבטל.','Go back in the file picker to cancel.')+'</p>';
      case 'preview':return preview(s,choice);
      case 'checking':case 'restoring':case 'cancelling':
        return '<div id="restore-progress">'+progress(s)+'</div>'+
          '<p>'+t('אפשר לסגור את החלון ולחזור לארכיון. התחלת הקלטה תפסיק את השחזור.','You can close this window and return to Library. Starting a recording interrupts the restore.')+'</p>'+
          (s.state==='cancelling'?'':cancel());
      default:
        return '<p role="status">'+(s.state==='completed'?warning()+'. '+manual():s.state==='failed'?
          error(s.errorCode):t('השחזור הופסק.','The restore stopped.'))+'</p>'+
          action('dismiss',t('סיום','Done'),'primary');
    }
  }
  const sheet=()=>modal.querySelector('.restore-sheet');
  function show(s,choice){
    if(!s){toast(error());return}
    popup('restore',states()[s.state],'<section class="restore-sheet">'+content(s,choice)+'</section>');
    const view=sheet();
    view.dataset.step=s.state;
    view.dataset.preview=s.previewId||'';
    const title=modal.querySelector('#dialog-title');
    title.tabIndex=-1;
    title.focus({preventScroll:true});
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
      if(s.state!=='preview'||s.previewId===current.dataset.preview&&
          current.querySelector('[data-restore="confirm"]').disabled===!enabled(s))return;
    }
    show(s,s.previewId===current.dataset.preview?Number(current.querySelector('#restore-days')?.value):undefined);
  }
  modal.addEventListener('click',e=>{
    const target=e.target.closest('[data-restore]'),view=sheet();
    if(!target||!view?.contains(target)||target.disabled)return;
    const kind=target.dataset.restore,s=read();
    if(!s){toast(error());return}
    if(view.dataset.step!==s.state||s.state==='preview'&&s.previewId!==view.dataset.preview){
      show(s);toast(error('changed'));return;
    }
    let result;
    if(kind==='choose'&&s.state==='idle'&&!busy())result=call('restoreTimeline',{consent:true},true);
    if(kind==='cancel'&&['checking','restoring','preview'].includes(s.state))result=call('cancelRestore',{},true);
    if(s.state==='preview'&&(kind==='confirm'||kind==='recheck')){
      const retentionDays=Number(view.querySelector('#restore-days').value);
      if(kind==='recheck'||!enabled(s)||!days.includes(retentionDays)){show(s,retentionDays);return}
      result=call('confirmRestore',{consent:true,previewId:s.previewId,retentionDays},true);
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
