'use strict';
// Text annotations only. Android and the portable exporter check these same
// UTF-16 boundaries. Alias inputs never modify the waveform or ASR word list.
window.createAtlasTurns=(t,esc)=>{
  const base=/[\p{L}\p{N}\p{S}]/u;
  const lexical=/^["'(\[{«‹‘“‚„׳״]*[\p{L}\p{N}\p{S}]/u;
  const malformed=/[\ud800-\udfff]/u;
  const invalid=/[\p{Cc}\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ufeff]/u;
  const unit=24;
  function labelsOK(label){
    return typeof label==='string'&&label.length>0&&label.length<=80&&label.trim()===label&&
      !malformed.test(label)&&!invalid.test(label)&&base.test(label)&&!/^(?:s[0-9]{3,6}|unknown)$/iu.test(label);
  }
  function tokens(text){
    if(typeof text!=='string'||!text.length||text.length>8192||malformed.test(text))return [];
    const result=[];
    let seen=false;
    for(const match of text.matchAll(/\P{White_Space}+/gu)){
      const term=match[0],word=lexical.test(term);
      result.push({term,start:match.index,available:word&&seen});
      if(word)seen=true;
    }
    return result;
  }
  function valid(row){
    const turns=row?.speakerTurns;
    if(!Array.isArray(turns)||turns.length<2||turns.length>16||row.speaker!=='unknown'||
       !['user_turns','imported_turns'].includes(row.attribution))return false;
    const allowed=new Set(tokens(row.text).filter(w=>w.available).map(w=>w.start));
    return turns.every((part,i)=>part&&typeof part==='object'&&Object.keys(part).length===2&&
      Number.isInteger(part.start)&&labelsOK(part.speaker)&&(!i?part.start===0:
        allowed.has(part.start)&&part.start>turns[i-1].start&&part.speaker!==turns[i-1].speaker));
  }
  const slice=(text,turns,i)=>esc(text.slice(turns[i].start,turns[i+1]?.start));
  const provenance=(row,file)=>file?t('חלוקת דוברים מהקובץ','Speaker turns from file'):
    row.attribution==='imported_turns'?t('חלוקת דוברים מיובאת','Imported speaker turns'):
    t('חלוקת דוברים ידנית','Manual speaker turns');
  function render(row,language,file){
    const parts=row.speakerTurns;
    return '<div class="spoken"><small>'+provenance(row,file)+' · '+t('ללא אימות זהות','Identity unverified')+'</small>'+
      parts.map((part,i)=>'<div class="spoken-turn"><bdi>'+esc(part.speaker)+'</bdi><blockquote dir="auto"'+language+'>'+
        slice(row.text,parts,i)+'</blockquote></div>').join('')+'</div>';
  }

  function editor(panel,row){
    const words=tokens(row.text),existing=valid(row)?row.speakerTurns:null;
    if(!words.some(w=>w.available)){panel.hidden=true;return null}
    const $=selector=>panel.querySelector(selector);
    const text=document.querySelector('#review-text'),alias=document.querySelector('#review-speaker');
    const action=(name,html,attrs='',cls='link')=>'<button type="button" data-turn="'+name+'" class="'+cls+'" '+attrs+'>'+html+'</button>';
    let parts=existing?.map(p=>({...p}))||null,page=0;
    const note=()=>t('לפני החלוקה יש לשמור שינויים בנוסח או בכינוי.','Save wording or alias changes before splitting.');
    function status(message,focus){
      const el=$('[role=status]');
      el.textContent=message;
      if(focus){el.focus();el.scrollIntoView({block:'nearest'})}
    }
    function checkDirty(){
      if(parts)return;
      const dirty=text.dataset.dirty==='true'||alias.value!==(row.speaker||'');
      $('[data-turn=begin]').disabled=dirty;
      status(dirty?note():'');
    }
    function wordButtons(){
      const last=page*unit+unit>=words.length;
      const labels=words.slice(page*unit,page*unit+unit).map(({term,start,available})=>{
        if(!available)return '<bdi>'+esc(term)+'</bdi>';
        const marked=parts.some(p=>p.start===start);
        return action('cut','<bdi>'+esc(term)+'</bdi>',
          'data-pos="'+start+'" aria-pressed="'+marked+'" aria-label="'+
          esc(t('החלפת דובר לפני ','Speaker change before ')+term)+'"','turn-word');
      }).join(' ');
      const pages=words.length>unit?'<div class="paging">'+
        action('prev',t('הקודם','Previous'),page?'':'disabled')+
        '<bdi>'+(page+1)+' / '+Math.ceil(words.length/unit)+'</bdi>'+
        action('next',t('הבא','Next'),last?'disabled':'')+'</div>':'';
      $('#turn-words').innerHTML='<div class="turn-tokens" dir="auto">'+labels+'</div>'+pages;
    }
    function preview(){
      $('#turn-preview').innerHTML=parts.map((part,i)=>'<div class="turn-slice">'+
        '<label>'+t('כינוי למקטע ','Alias for part ')+(i+1)+
        '<input data-part="'+i+'" maxlength="80" dir="auto" autocomplete="off" autocapitalize="off" spellcheck="false" value="'+
        esc(part.speaker)+'" aria-describedby="turn-slice-'+i+'"></label>'+
        '<blockquote id="turn-slice-'+i+'" dir="auto">'+slice(row.text,parts,i)+'</blockquote></div>').join('');
    }
    function paint(){
      text.readOnly=!!parts;
      alias.disabled=!!parts;
      alias.closest('label').hidden=!!parts;
      const message='<small role="status" tabindex="-1"></small>';
      if(!parts){
        panel.innerHTML=action('begin',t('חלוקה בין דוברים','Split speakers'),'','soft')+message;
        checkDirty();return;
      }
      if(!parts.length){
        panel.innerHTML='<small>'+t('שמירת גרסה תסיר את החלוקה ותסמן את הקול כלא מזוהה. הגרסאות הקודמות יישארו בהיסטוריה.',
          'Saving removes this split and sets the voice to unknown. Earlier versions remain in History.')+'</small>'+
          action('undo',t('ביטול ההסרה','Undo removal'))+message;
        return;
      }
      panel.innerHTML='<div class="row"><strong>'+t('חלוקה בין דוברים','Split speakers')+'</strong>'+
        action('clear',existing?t('הסרת החלוקה','Remove split'):t('ביטול חלוקה','Cancel split'))+'</div>'+
        '<small>'+t('בחרו את המילה הראשונה של כל דובר חדש. לחיצה נוספת מבטלת גבול. החלוקה מתייחסת לטקסט בלבד.',
          'Choose the first word of each new turn. Tap again to merge. These are text boundaries only.')+'</small>'+
        '<div id="turn-words"></div>'+message+
        '<small>'+t('תצוגה מקדימה · הכינויים חלים על הקטע הזה בלבד. אין שינוי בהצעות למילים או אימות זהות.',
          'Preview · aliases apply only to this excerpt. Word hypotheses stay unchanged. Identities remain unverified.')+'</small>'+
        '<div id="turn-preview"></div>';
      wordButtons();preview();
    }
    text.addEventListener('input',checkDirty);
    alias.addEventListener('input',checkDirty);
    panel.addEventListener('input',e=>{
      const input=e.target.closest('[data-part]');
      if(!input)return;
      parts[Number(input.dataset.part)].speaker=input.value;
      input.removeAttribute('aria-invalid');status('');
    });
    panel.addEventListener('click',e=>{
      const target=e.target.closest('[data-turn]');
      if(!target)return;
      e.preventDefault();
      const name=target.dataset.turn;
      if(name==='begin'||name==='undo'){
        parts=name==='undo'?existing.map(p=>({...p})):[{start:0,speaker:''}];
        page=0;paint();
        ($('.turn-word')||$('[data-turn=next]')).focus();return;
      }
      if(name==='clear'){
        parts=existing?[]:null;paint();$('button').focus();return;
      }
      if(name==='prev'||name==='next'){
        page+=name==='next'?1:-1;
        wordButtons();($('.turn-word')||$('.paging button:enabled')).focus();return;
      }
      if(name!=='cut')return;
      const start=Number(target.dataset.pos),at=parts.findIndex(p=>p.start===start);
      if(at>=0)parts.splice(at,1);
      else {
        if(parts.length===16){status(t('ניתן ליצור עד 16 מקטעים.','Up to 16 turns per excerpt.'),true);return}
        parts.push({start,speaker:''});parts.sort((a,b)=>a.start-b.start);
      }
      target.setAttribute('aria-pressed',String(at<0));
      status(t('מספר מקטעים','Turns')+' · '+parts.length);
      preview();
    });
    paint();
    return function collect(){
      if(!parts)return {};
      if(parts.length===1){
        status(t('בחרו את המילה הראשונה של הדובר הבא או בטלו את החלוקה.','Choose the first word of the next speaker or cancel the split.'),true);
        return null;
      }
      for(let i=0;i<parts.length;i++){
        if(labelsOK(parts[i].speaker)&&parts[i].speaker!==parts[i-1]?.speaker)continue;
        const input=$('[data-part="'+i+'"]');
        input.setAttribute('aria-invalid','true');
        status(t('הזינו כינוי שונה מהקודם, עד 80 תווים, ללא רווחים בקצוות או מזהים שמורים כמו S001 או unknown.',
          'Use a different alias from the previous turn, up to 80 characters. Avoid outer spaces, S001-style IDs and unknown.'));
        input.focus();return null;
      }
      if(existing&&existing.length===parts.length&&parts.every((p,i)=>p.start===existing[i].start&&p.speaker===existing[i].speaker))return {};
      return {speakerTurns:parts};
    };
  }
  return Object.freeze({valid,provenance,render,editor});
};
