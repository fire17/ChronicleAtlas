'use strict';
(()=>{
  const $=selector=>document.querySelector(selector);
  const data=JSON.parse($('#source').textContent);
  const {items,voices}=data;
  const filters={status:'',part:'',voice:'',flag:''};
  const hosted=typeof window.AtlasClip==='function';
  let he=true,visible=[],index=0,token=null,consent=false,clip=null,url=null;
  const t=(a,b)=>he?a:b;
  const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const pad=(n,k=2)=>String(n).padStart(k,'0');
  const ms=n=>(n>=3600000?pad(Math.floor(n/3600000))+':':'')+pad(Math.floor(n/60000)%60)+':'+pad(Math.floor(n/1000)%60)+'.'+pad(n%1000,3);
  const range=(a,b)=>`<bdi class="time" dir="ltr">${ms(a)} – ${ms(b)}</bdi>`;
  const score=v=>v===null?t('לא זמין','Unavailable'):`<bdi dir="ltr">${Number((100*v).toFixed(1))}%</bdi>`;
  const voice=i=>i<0?t('לא ידוע','Unknown'):voices[i];
  const status=s=>s==='draft'?t('טיוטה','Draft'):t('ללא הכרעה','Abstained');
  const labels={
    low_confidence:['ביטחון נמוך','Low confidence'], ambiguous:['שיוך לא ברור','Ambiguous match'],
    insufficient_audio:['אין מספיק שמע','Insufficient audio'], bleed:['זליגה בין הערוצים','Channel bleed'],
    duplicate:['חשד לכפילות','Possible duplicate'], timing:['תזמון לא ודאי','Timing uncertain'],
    model_disagreement:['אי הסכמה בין מודלים','Model disagreement'], missing_speech:['ייתכן שחסר דיבור','Possibly missing speech'],
    unsupported:['לא נתמך','Unsupported'], other:['אזהרה נוספת','Other warning']
  };
  const flags=values=>values.length?`<div class="warnings">${values.map(v=>`<span>${t(...labels[v])}</span>`).join('')}</div>`:'';
  const options=(array,current)=>array.map(([value,text])=>`<option value="${value}"${String(value)===String(current)?' selected':''}>${esc(text)}</option>`).join('');
  const distinct=values=>Array.from(new Set(values));
  const allFlags=item=>item.flags.concat(item.channels.flatMap(c=>c.flags));
  const allVoices=item=>item.channels.flatMap(c=>[c.voice,...c.candidates]);
  const parts=distinct(items.map(r=>r.part)).sort((a,b)=>a-b);
  const candidates=distinct(items.flatMap(allVoices)).sort((a,b)=>a-b);
  const reasons=distinct(items.flatMap(allFlags));
  const chevron=`<svg viewBox="0 0 20 20" width="20" height="20" aria-hidden="true"><path d="M8 4l6 6-6 6" stroke="currentColor" fill="none" stroke-width="1.8"/></svg>`;
  const emblem=`<svg width="39" height="30" viewBox="0 0 39 30" aria-hidden="true"><g fill="none" stroke-width="2.5" stroke-linecap="round">
    <path d="M2 18 C9 18 9 5 16 5 S24 24 31 24 Q35 24 37 18" stroke="#b7a2ff"/>
    <path d="M2 11 C11 11 9 25 16 25 S24 6 31 6 Q35 6 37 11" stroke="#ffbd80"/></g></svg>`;

  function filter(name,label,values){
    return `<label>${label}<select id="${name}" data-filter="${name}">${options([['',t('הכול','All')],...values],filters[name])}</select></label>`;
  }
  function header(){
    document.documentElement.lang=he?'he':'en';
    document.documentElement.dir=he?'rtl':'ltr';
    document.title='Atlas · '+t('קולות חופפים','Overlapping voices');
    $('header').innerHTML=`<div class="top"><b dir="ltr">${emblem} ATLAS</b>
      <button id="language" lang="${he?'en':'he'}">${t('English','עברית')}</button></div>
      <h1>${t('קולות חופפים','Overlapping voices')}</h1>
      <p>${t('ניסוי בהפרדת דיבור לשני ערוצים משוערים. המילים והשיוך לקולות הם הצעות של מודל. רק ההקלטה המקורית זמינה להאזנה.',
            'Experimental two-channel separation. The model proposes words and possible voices. Only the original recording is available for listening.')}</p>`;
    $('nav').setAttribute('aria-label',t('סינון קטעים','Filter intervals'));
    $('nav').innerHTML=
      filter('status',t('מצב','Status'),['draft','abstain'].map(v=>[v,status(v)]))+
      filter('part',t('חלק בהקלטה','Source part'),parts.map(v=>[v,v]))+
      filter('voice',t('קול אפשרי','Possible voice'),candidates.map(v=>[v,voice(v)]))+
      filter('flag',t('אזהרה','Warning'),reasons.map(v=>[v,t(...labels[v])]))+
      `<button id="reset">${t('איפוס','Reset')}</button>`;
    $('footer').innerHTML=t('הזמנים משוערים מתחילת החלק. הציונים משקפים את הערכת המודל. אין כאן אימות של זהות או של הנוסח. מקשי Page Up ו־Page Down מחליפים קטע. מקשי החצים עוברים בין מילים בערוץ.',
      'Times are estimates from the start of the part. Model scores cannot verify identity or wording. Page Up and Page Down change intervals. Arrow keys move between words within a channel.');
  }

  function timeline(item){
    const {windowStartMs:a,windowEndMs:b,startMs,endMs,channels}=item;
    const x=v=>1000*(v-a)/(b-a),w=(s,e)=>Math.max(0.5,x(e)-x(s));
    const lane=(row,k)=>row.words.map(([,s,e],i)=>`<rect x="${x(s)}" y="${k*31+13}" width="${w(s,e)}" height="17" rx="4" class="band line${k} ${token?.k===k&&token.i===i?'active':''}"/>`).join('');
    const location=`<rect x="${x(startMs)}" y="0" width="${w(startMs,endMs)}" height="74" class="target"/>`;
    const edges=[startMs,endMs].map(v=>`<path d="M${x(v)} 0v74" class="edge"/>`).join('');
    return `<div class="plot">
      <div class="window">${t('חלון ניתוח','Analysis window')} · ${range(a,b)}</div>
      <div class="chart" dir="ltr">${channels.length?'<div class="key" aria-hidden="true"><b class="a">A</b><b class="b">B</b></div>':''}
        <svg viewBox="0 0 1000 74" preserveAspectRatio="none" aria-hidden="true">
          ${Array.from({length:21},(_,i)=>`<path d="M${i*50} 0v74" class="tick"/>`).join('')}
          ${location}${channels.map(lane).join('')}${edges}
        </svg>
      </div>
      <div class="legend">${t('האזור המסומן הוא טווח החפיפה המשוער','Shaded area shows the estimated overlap')}${channels.length?t(' · הפסים מציינים תזמון מילים',' · Bars show word timing'):''}</div>
    </div>`;
  }

  function channel(c,k){
    const id=k?'B':'A', selected=token?.k===k;
    const tokens=c.words.map(([text],i)=>`<button class="word" data-k="${k}" data-i="${i}"
       tabindex="${(selected?token.i:0)===i?0:-1}" aria-pressed="${selected&&token.i===i}">${esc(text)}</button>`).join('');
    const possible=c.candidates.map(v=>`<bdi>${esc(voice(v))}</bdi>`).join(' · ');
    return `<article class="channel ${k?'b':'a'}">
      <h3><bdi>${t('ערוץ','Channel')} ${id}</bdi><span>${t('טיוטת מכונה · לא אומתה','Machine draft · unverified')}</span></h3>
      ${tokens?`<div dir="auto" class="tokens">${tokens}</div>`:`<p>${t('אין מילים מוצעות בטווח זה','No proposed words in range')}</p>`}
      <div class="inspect" aria-live="polite"></div>
      <div class="estimate"><span>${t('קול אפשרי','Possible voice')} <strong><bdi>${esc(voice(c.voice))}</bdi></strong></span>
      <span>${t('ציון המודל','Model score')} <strong>${score(c.confidence)}</strong></span></div>
      ${possible?`<div class="others">${t('מועמדים נוספים','Other candidates')} · ${possible}</div>`:''}
      ${flags(c.flags)}
    </article>`;
  }
  function inspect(moveFocus=false){
    document.querySelectorAll('.channel').forEach((article,k)=>{
      const selected=token?.k===k,c=items[index].channels[k];
      const details=article.querySelector('.inspect');
      details.innerHTML=c.words.length?t('בחרו מילה לבדיקת התזמון והציון שלה','Select a word to inspect its time and score'):'';
      if(selected){
        const [,s,e,confidence]=c.words[token.i];
        details.innerHTML=range(s,e)+`<span>${t('ציון מילה','Word score')} · ${score(confidence)}</span>`;
      }
      article.querySelectorAll('.word').forEach((button,i)=>{
        const active=selected&&token.i===i;
        button.setAttribute('aria-pressed',String(active));
        button.tabIndex=(selected?token.i:0)===i?0:-1;
        if(active&&moveFocus)button.focus({preventScroll:false});
      });
      document.querySelectorAll('.line'+k).forEach((r,i)=>r.classList.toggle('active',selected&&token.i===i));
    });
  }

  function original(item){
    const playable=item.playback||item.refs.some(r=>r[3]!==null);
    const intro=t('קטעי מקור באטלס','Atlas source excerpts');
    const noRef=t('אין באטלס קטע מקור שחופף לטווח הזה. ייתכן פער בתמלול.','No Atlas excerpt intersects this interval. The transcript may have a gap.');
    const permission=hosted&&playable?`<label class="permission"><input type="checkbox" id="permit"${consent?' checked':''}>
        ${t('יש לי רשות להאזין לקטעי המקור במכשיר זה.','I have permission to play original excerpts on this device.')}</label>`:'';
    const refs=item.refs.map(([n,a,b,end])=>{
      const link=`<a dir="ltr" href="${esc(data.atlas)}#e-${n}" rel="noreferrer noopener" target="_blank">Atlas #e-${n} ↗</a>`;
      const clipRange=end!==null?`<small>${t('טווח ההשמעה','Playable range')} · ${range(a,end)}</small>`:'';
      const play=!hosted?'':end===null?`<small>${t('הטווח אינו זמין להשמעה','Target outside available clip')}</small>`:
        `<button data-play="${n}"${consent?'':' disabled'}>${t('השמעת המקור','Play original')} <bdi>#${n}</bdi></button>`;
      return `<div class="source">${link}<div>${range(a,b)}${end!==b?clipRange:''}</div>${play}</div>`;
    }).join('');
    const windowClip=hosted&&item.playback?`<div class="source">
      <button data-play="0"${consent?'':' disabled'}>${t('השמעת חלון המקור','Play original window')}</button>
      ${range(item.windowStartMs,item.windowEndMs)}</div>`:'';
    $('#original').innerHTML=`<h2>${intro}</h2>${permission}${windowClip}
      ${item.refs.length?refs:`<p class="gap">${noRef}</p>`}
      <div id="player"></div><p id="notice" role="status"></p>`;
  }

  function stop(){
    if(clip)clip.abort();
    clip=null;
    const audio=$('audio');
    if(audio){audio.pause();audio.removeAttribute('src');audio.load()}
    if(url)URL.revokeObjectURL(url);
    url=null;
    if($('#player'))$('#player').replaceChildren();
    if($('#notice'))$('#notice').textContent='';
  }
  async function play(n){
    const item=items[index],whole=n===0&&item?.playback;
    const ref=whole?[0,item.windowStartMs,item.windowEndMs,item.windowEndMs]:item?.refs.find(r=>r[0]===n);
    if(!hosted||!consent||!ref||ref[3]===null)return;
    stop();
    const request=new AbortController();
    clip=request;
    const [,start,,playable]=ref;
    $('#notice').textContent=t('בדיקת המקור…','Checking source…');
    try{
      const blob=await window.AtlasClip(whole?undefined:n,undefined,request.signal,whole||undefined);
      if(request!==clip)return;
      // The local adapter returns 16 kHz mono signed PCM16 in a 44-byte WAV envelope.
      const required=Math.min(item.endMs,playable)-start;
      if(blob.type!=='audio/wav'||blob.size<44+required*32||blob.size>44+(playable-start)*32)throw Error();
      url=URL.createObjectURL(blob);
      const audio=document.createElement('audio');
      audio.controls=true;
      audio.setAttribute('controlslist','nodownload');
      audio.setAttribute('aria-label',whole?t('חלון המקור','Original window'):t('קטע המקור','Source excerpt')+' #'+n);
      audio.src=url;
      $('#player').replaceChildren(audio);
      audio.currentTime=Math.max(0,item.startMs-start-150)/1000;
      $('#notice').textContent=t('השמעת הקלטת המקור','Playing original recording')+(whole?'':' #'+n);
      await audio.play();
    }catch(e){
      if(clip!==request)return;
      if(e.name==='NotAllowedError'&&$('audio')){
        $('#notice').textContent=t('המקור מוכן. השתמשו בנגן.','Source ready. Use the player controls.');
      }else{
        stop();
        $('#notice').textContent=t('המקור חסר, קצר או לא עבר בדיקה.','Source unavailable, incomplete or unverified.');
      }
    }
  }

  function refresh(focus=''){
    stop();
    const pos=visible.indexOf(index),item=items[index],review=$('#review');
    if(!item){
      review.innerHTML=`<p role="status">${t('אין קטעים מתאימים. אפשר לאפס את המסננים.','No matching intervals. Try resetting the filters.')}</p>`;
      $('#original').replaceChildren();
      return;
    }
    const count=`<bdi dir="ltr">${pos+1} / ${visible.length}</bdi>`;
    const selection=visible.map(i=>[i,`#${i+1} · ${items[i].part} · ${ms(items[i].startMs)}`]);
    const head=`<div class="pager">
      <div><div class="part" role="status">${t('חלק','Part')} ${item.part} · ${t('קטע','Interval')} <bdi>#${index+1}</bdi> · ${status(item.status)}</div>
      <h2>${range(item.startMs,item.endMs)}</h2></div>
      <div class="controls">
        <span>${count}</span>
        <button aria-label="${t('הקטע הקודם','Previous interval')}" id="prev"${pos===0?' disabled':''}>${chevron}</button>
        <select id="jump" dir="ltr" aria-label="${t('מעבר לקטע','Jump to interval')}">${options(selection,index)}</select>
        <button aria-label="${t('הקטע הבא','Next interval')}" id="next"${pos===visible.length-1?' disabled':''}>${chevron}</button>
      </div></div>`;
    const abstain=`<div class="abstain"><h3>${t('אין הכרעה בטווח זה','No reliable draft for this interval')}</h3>
      <p>${t('המודל נמנע מהכרעה. המילים ושיוכי הקול אינם מוצגים. אפשר לבדוק את המקור הזמין.',
            'The model abstained. Words and voice assignments are withheld. Check the original where available.')}</p></div>`;
    review.innerHTML=head+timeline(item)+flags(item.flags)+
      (item.status==='draft'?`<div class="pair">${item.channels.map(channel).join('')}</div>`:abstain);
    inspect();
    original(item);
    if(focus){
      const target=$('#'+focus);
      (target&&!target.disabled?target:$('#jump')).focus({preventScroll:true});
    }
  }
  function update(){
    visible=[];
    items.forEach((item,i)=>{
      if((!filters.status||item.status===filters.status)&&(!filters.part||item.part===+filters.part)&&
         (!filters.voice||allVoices(item).includes(+filters.voice))&&(!filters.flag||allFlags(item).includes(filters.flag)))visible.push(i);
    });
    if(!visible.includes(index))index=visible[0]??-1;
    token=null;
    refresh();
  }
  function go(i,focus){
    if(i===undefined||i===index)return;
    index=i;token=null;refresh(focus);
  }
  function step(n,focus){
    go(visible[visible.indexOf(index)+n],focus);
  }
  document.addEventListener('click',event=>{
    const btn=event.target.closest('button');
    if(!btn||btn.disabled)return;
    if(btn.dataset.play)return play(+btn.dataset.play);
    if(btn.classList.contains('word')){
      token={k:+btn.dataset.k,i:+btn.dataset.i};
      return inspect();
    }
    switch(btn.id){
      case 'language':he=!he;header();refresh();$('#language').focus();break;
      case 'reset':
        for(const key of Object.keys(filters))filters[key]='';
        header();update();$('#reset').focus();break;
      case 'next':step(1,'next');break;
      case 'prev':step(-1,'prev');break;
    }
  });
  document.addEventListener('change',event=>{
    const el=event.target;
    if(el.dataset.filter){
      filters[el.dataset.filter]=el.value;
      return update();
    }
    if(el.id==='jump')go(+el.value,'jump');
    if(el.id==='permit'){
      consent=el.checked;
      if(!consent)stop();
      for(const b of document.querySelectorAll('[data-play]'))b.disabled=!consent;
    }
  });
  document.addEventListener('keydown',event=>{
    const el=event.target;
    if(event.ctrlKey||event.altKey||event.metaKey||event.shiftKey||el.closest('audio'))return;
    const key=event.key;
    if(key==='Escape'){stop();return}
    if(el.matches('select:not(#jump)'))return;
    if(key==='PageUp'||key==='PageDown'){
      event.preventDefault();
      step(key==='PageUp'?-1:1,'jump');
      $('#review').scrollIntoView({block:'start'});
      return;
    }
    if(!el.classList.contains('word'))return;
    const k=+el.dataset.k,dir=getComputedStyle(el.parentNode).direction==='rtl'?-1:1;
    const last=items[index].channels[k].words.length-1;
    let i=+el.dataset.i;
    if(key==='ArrowRight')i+=dir;
    else if(key==='ArrowLeft')i-=dir;
    else if(key==='Home')i=0;
    else if(key==='End')i=last;
    else return;
    event.preventDefault();
    token={k,i:Math.max(0,Math.min(last,i))};
    inspect(true);
  });
  window.addEventListener('pagehide',()=>{
    consent=false;stop();
    if($('#permit'))$('#permit').checked=false;
    for(const b of document.querySelectorAll('[data-play]'))b.disabled=true;
  });
  header();
  update();
})();
