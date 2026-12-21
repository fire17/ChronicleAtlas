'use strict';
(()=>{
const $=s=>document.querySelector(s),main=$('main'),dialog=$('dialog');
const set=JSON.parse($('#samples').textContent);
$('#samples').remove();
const server=typeof window.AtlasClip==='function';
const codes=Array.from({length:16},(_,i)=>'V'+String(i+1).padStart(2,'0'));
const flags=['unknown','uncertain','remote','nonSpeech'];
const schema='atlas.annotation.v1',spanLimit=64;
const fresh=()=>set.samples.map(()=>({spans:[],skipped:false}));
let en=false,consent=false,index=0,samples=fresh(),roster=[];
let draft,edit=-1,dirty=false,pending=null,serial=0,playToken=0,noticeTimer;
let pcm=null,cursor=0,context=null,playing=null,frame=0,loading=false,controller=null;
let original=null,originalPart=-1;
const item=()=>set.samples[index],row=()=>samples[index];
const t=(he,eng)=>en?eng:he;
const pad=n=>String(n).padStart(2,'0');
const ms=n=>pad(Math.floor(n/60000))+':'+pad(Math.floor(n/1000)%60)+'.'+String(n%1000).padStart(3,'0');
const bdi=s=>'<bdi dir="ltr">'+s+'</bdi>';
const timing=span=>bdi(ms(span.startMs)+' – '+ms(span.endMs));
const stateTitle=key=>({
  pending:t('ממתין','Pending'),skipped:t('דילוג','Skipped'),partial:t('חלקי','Partial'),saved:t('סומן במלואו','Complete')
})[key];
const flagNames=()=>({
  unknown:t('קול לא מזוהה','Unknown voice'),uncertain:t('יש ספק','Uncertain'),
  nonSpeech:t('ללא דיבור','No speech'),remote:t('קול מרחוק','Remote voice')
});
const btn=(action,html,style='',extra='')=>'<button type="button" data-act="'+action+'" class="'+style+'" '+extra+'>'+html+'</button>';
const disabled=yes=>yes?'disabled':'';
const pressed=yes=>'aria-pressed="'+!!yes+'"';
const icons={
  play:'M7 4 20 12 7 20Z',pause:'M8 5v14m8-14v14',wave:'M2 10v4m4-8v12m4-16v20m4-15v10m4-8v6m4-4v2',
  plus:'M5 12h14M12 5v14',down:'M12 2v13m-5-5 5 5 5-5M4 16v5h16v-5',up:'M12 15V2m-5 5 5-5 5 5M4 16v5h16v-5',
  check:'m4 12 5 5L20 6',back:'m14 6-6 6 6 6',next:'m10 6 6 6-6 6',repeat:'M4 6v6h6M5 12a8 8 0 1 1 2 6',
  shield:'M12 2 3 6v5c0 5 4 9 9 11 5-2 9-6 9-11V6ZM8 12l3 3 5-6',
  edit:'M4 16 16 4l4 4-12 12H4Zm10-10 4 4'
};
const ico=key=>'<svg aria-hidden="true" viewBox="0 0 24 24"><path d="'+icons[key]+'"/></svg>';
const tool=(act,key,label,style='',extra='')=>btn(act,ico(key),style,'aria-label="'+label+'" title="'+label+'" '+extra);
const notify=message=>{
  clearTimeout(noticeTimer);$('#notice').textContent=message||'';
  if(message)noticeTimer=setTimeout(()=>{$('#notice').textContent=''},5500);
};
const need=ok=>{if(!ok)throw Error('Invalid input')};
const own=(value,keys)=>value&&typeof value==='object'&&!Array.isArray(value)&&
  Object.keys(value).length===keys.length&&keys.every(k=>Object.hasOwn(value,k));
const interval=(span,last)=>Number.isSafeInteger(span.startMs)&&Number.isSafeInteger(span.endMs)&&
  span.startMs>=0&&span.startMs<span.endMs&&span.endMs<=last;
const legalSpan=(s,last,labels)=>own(s,['startMs','endMs','voices','confidence',...flags])&&
  interval(s,last)&&flags.every(k=>typeof s[k]==='boolean')&&Array.isArray(s.voices)&&
  s.voices.length<=labels.length&&s.voices.every(v=>labels.includes(v))&&new Set(s.voices).size===s.voices.length&&
  s.nonSpeech!==!!(s.voices.length||s.unknown)&&!(s.nonSpeech&&s.remote)&&
  Number.isFinite(s.confidence)&&s.confidence>=0&&s.confidence<=1;
function gaps(spans,end){
  let at=0;const out=[];
  for(const span of spans){
    if(at<span.startMs)out.push({startMs:at,endMs:span.startMs});
    at=span.endMs;
  }
  if(at<end)out.push({startMs:at,endMs:end});
  return out;
}
function status(r,source){
  return !r.spans.length?(r.skipped?'skipped':'pending'):gaps(r.spans,source.sourceDurationMs).length?'partial':'saved';
}
function exportData(){
  return {schema,setSignature:set.setSignature,roster:[...roster],samples:samples.map((r,i)=>{
    const source=set.samples[i],{anchor,signature,durationMs,sourceDurationMs}=source;
    return {anchor,signature,durationMs,sourceDurationMs,status:status(r,source),
      spans:r.spans,uncovered:gaps(r.spans,sourceDurationMs)};
  })};
}
function readDraft(data){
  need(own(data,['schema','setSignature','roster','samples'])&&data.schema===schema&&data.setSignature===set.setSignature);
  const labels=data.roster;
  need(Array.isArray(labels)&&labels.length<=16&&labels.every(v=>codes.includes(v))&&new Set(labels).size===labels.length);
  need(Array.isArray(data.samples)&&data.samples.length===set.samples.length);
  const restored=data.samples.map((saved,i)=>{
    const source=set.samples[i],same=['anchor','signature','durationMs','sourceDurationMs'];
    need(own(saved,[...same,'status','spans','uncovered'])&&same.every(k=>saved[k]===source[k]));
    need(Array.isArray(saved.spans)&&saved.spans.length<=spanLimit);
    let at=0;
    for(const s of saved.spans){
      need(legalSpan(s,source.durationMs,labels)&&s.startMs>=at);
      at=s.endMs;
    }
    const uncovered=gaps(saved.spans,source.sourceDurationMs);
    need(Array.isArray(saved.uncovered)&&saved.uncovered.length===uncovered.length&&saved.uncovered.every((g,j)=>
      own(g,['startMs','endMs'])&&g.startMs===uncovered[j].startMs&&g.endMs===uncovered[j].endMs));
    const restored={skipped:saved.status==='skipped',spans:saved.spans};
    need(saved.status===status(restored,source));
    return restored;
  });
  return {labels,samples:restored};
}
function pick(startMs,endMs,n=-1){
  edit=n;dirty=false;
  draft=n>=0?{...row().spans[n],voices:[...row().spans[n].voices]}:{
    startMs,endMs,voices:[],unknown:false,uncertain:false,nonSpeech:false,remote:false,confidence:null
  };
}
function nextGap(){
  const gap=gaps(row().spans,item().durationMs)[0];
  if(gap)pick(gap.startMs,gap.endMs);
  else pick(0,0,0);
}
function countProgress(list){
  const totals={pending:0,saved:0,partial:0,skipped:0};
  list.forEach((r,i)=>totals[status(r,set.samples[i])]++);
  return totals;
}
function stats(list){
  return Object.entries(countProgress(list)).map(([k,n])=>
    '<span class="'+k+'">'+bdi(n)+' '+stateTitle(k)+'</span>').join('');
}

// Decode only the chosen source interval. A file-mode recording is hashed
// before reading its PCM, without a browser database or an audio URL.
function decode(bytes,offsetMs,durationMs){
  const view=new DataView(bytes),size=view.byteLength;
  const u16=i=>view.getUint16(i,true),u32=i=>view.getUint32(i,true);
  const tag=i=>String.fromCharCode(...new Uint8Array(bytes,i,4));
  need(size>=44&&tag(0)==='RIFF'&&tag(8)==='WAVE'&&u32(4)===size-8);
  let rate,channels,start,length;
  for(let p=12;p+8<=size;){
    const id=tag(p),n=u32(p+4),a=p+8;
    need(a+n<=size);
    if(id==='fmt '){
      need(rate==null&&n>=16&&u16(a)===1&&u16(a+14)===16);
      channels=u16(a+2);rate=u32(a+4);
      need((channels===1||channels===2)&&rate>=8000&&rate<=96000&&u16(a+12)===channels*2);
    }
    if(id==='data'){need(start==null);start=a;length=n}
    p=a+n+(n%2);
  }
  need(rate&&length&&length%(2*channels)===0&&offsetMs<=length*1000/(2*channels*rate));
  const first=Math.round(offsetMs*rate/1000),last=Math.round((offsetMs+durationMs)*rate/1000);
  need(last>first&&last<=length/(2*channels));
  const audio=Array.from({length:channels},()=>new Float32Array(last-first));
  const peaks=new Float32Array(420);
  for(let frame=0;frame<last-first;frame++){
    const k=Math.floor(frame*peaks.length/(last-first));
    for(let ch=0;ch<channels;ch++){
      const value=view.getInt16(start+2*((first+frame)*channels+ch),true)/32768;
      audio[ch][frame]=value;
      peaks[k]=Math.max(peaks[k],Math.abs(value));
    }
  }
  return {rate,audio,peaks};
}
function stop(){
  playToken++;
  cancelAnimationFrame(frame);
  if(playing){
    const state=playing;playing=null;state.node.onended=null;
    try{state.node.stop()}catch{}
    state.node.disconnect();
  }
  showPlayer();
}
function clearAudio(release=false){
  serial++;controller?.abort();controller=null;loading=false;stop();pcm=null;cursor=0;
  if(release){original=null;originalPart=-1;context?.close().catch(()=>{});context=null}
}
async function load(sourceFile){
  if(!consent||loading)return;
  clearAudio();
  const version=serial,sample=item(),part=set.media[sample.media];
  loading=true;controller=new AbortController();notify('');renderPlayer();
  try{
    let bytes,offset;
    if(server){
      const clip=await window.AtlasClip(sample.anchor,undefined,controller.signal);
      need(clip.type==='audio/wav'&&clip.size<=704044);
      bytes=await clip.arrayBuffer();offset=0;
    }else{
      const file=sourceFile||(originalPart===sample.media?original:null);
      need(file&&file.size===part.bytes&&file.size<=128*1024*1024&&window.crypto?.subtle);
      bytes=await file.arrayBuffer();
      const sum=await crypto.subtle.digest('SHA-256',bytes);
      need([...new Uint8Array(sum)].map(b=>b.toString(16).padStart(2,'0')).join('')===part.sha256);
      offset=sample.partOffsetMs;
    }
    if(version!==serial)return;
    pcm=decode(bytes,offset,sample.durationMs);
    if(sourceFile){original=sourceFile;originalPart=sample.media}
    cursor=interval(draft,sample.durationMs)?draft.startMs:0;
  }catch{
    if(version!==serial)return;
    notify(server?t('לא ניתן לאמת את קטע המקור או לקרוא אותו במלואו.','Unable to verify or read the complete source excerpt.'):
      t('קובץ המקור לא תואם, אינו נתמך או חסר. ודאו שבחרתם את קובץ ה־WAV המקורי.','Source mismatch, unsupported format or short clip. Choose the original WAV.'));
  }finally{
    if(version===serial){loading=false;controller=null;renderPlayer();syncForm()}
  }
}
async function play(whole=false){
  if(!pcm||!consent)return;
  if(playing&&!whole){stop();return}
  stop();
  const range=whole?{startMs:0,endMs:item().durationMs}:draft;
  if(!interval(range,item().durationMs)){notify(t('תקנו את גבולות הטווח.','Check the interval boundaries.'));return}
  const audio=pcm,version=playToken,from=whole||cursor<range.startMs||cursor>=range.endMs?range.startMs:cursor;
  try{
    context??=new AudioContext();
    await context.resume();
    if(version!==playToken||pcm!==audio||document.hidden||dialog.open)return;
    const buffer=context.createBuffer(audio.audio.length,audio.audio[0].length,audio.rate);
    audio.audio.forEach((values,i)=>buffer.copyToChannel(values,i));
    const node=context.createBufferSource();node.buffer=buffer;node.connect(context.destination);
    const start=context.currentTime,end=range.endMs;
    playing={node};cursor=from;
    node.onended=()=>{if(playing?.node===node){cursor=end;stop()}};
    node.start(0,from/1000,(end-from)/1000);
    const tick=()=>{
      if(playing?.node!==node)return;
      cursor=Math.min(end,from+Math.round((context.currentTime-start)*1000));
      showPlayer();frame=requestAnimationFrame(tick);
    };
    tick();
  }catch{stop();notify(t('לא ניתן להתחיל בהשמעה בדפדפן הזה.','Playback is unavailable in this browser.'))}
}
function seek(n){
  stop();cursor=Math.max(0,Math.min(item().durationMs,Math.round(n)));showPlayer();
}
function wave(){
  const canvas=$('#wave');if(!canvas)return;
  const pen=canvas.getContext('2d'),w=canvas.width,h=canvas.height;
  const x=n=>n*w/item().durationMs;
  pen.clearRect(0,0,w,h);
  pen.fillStyle='#28403f';
  for(let i=0;i<=20;i++)pen.fillRect(i*w/20,0,1,h);
  pen.fillRect(0,h/2,w,1);
  if(interval(draft,item().durationMs)){
    pen.fillStyle='#bd875026';pen.fillRect(x(draft.startMs),0,x(draft.endMs-draft.startMs),h);
    pen.fillStyle='#f0b676';
    for(const n of [draft.startMs,draft.endMs])pen.fillRect(x(n)-2,0,4,h);
  }
  if(pcm)pcm.peaks.forEach((peak,i)=>{
    const height=Math.max(1,Math.round((h-22)*Math.sqrt(peak)));
    pen.fillStyle='#9be0d0';pen.fillRect(i*w/pcm.peaks.length,(h-height)/2,2,height);
  });
  for(const s of row().spans){
    pen.fillStyle=s.nonSpeech?'#a8b4c2':s.voices.length>1?'#c0a9f7':'#7bd2b9';
    pen.fillRect(x(s.startMs),h-7,x(s.endMs-s.startMs),7);
  }
  pen.fillStyle='#fff5d6';pen.fillRect(x(cursor)-1,0,3,h);
}
function showPlayer(){
  if(!$('#playhead'))return;
  $('#playhead').value=cursor;$('#playhead').setAttribute('aria-valuetext',ms(cursor));
  $('#clock').textContent=ms(cursor)+' / '+ms(item().durationMs);
  if($('#play').dataset.play!==String(!!playing)){
    $('#play').dataset.play=String(!!playing);
    $('#play').innerHTML=(playing?ico('pause'):ico('play'))+(playing?t('השהיה','Pause'):t('השמעת הטווח','Play selection'));
  }
  wave();
}

function heading(){
  document.documentElement.lang=en?'en':'he';document.documentElement.dir=en?'ltr':'rtl';
  document.title=t('אטלס · סימון קולות','Atlas · Voice labels');
  $('#head').innerHTML='<div class="brand">'+ico('wave')+'<b dir="ltr">ATLAS</b></div>'+
    '<div class="head-actions">'+(consent?
      btn('resume',ico('up')+t('המשך מקובץ','Resume'))+btn('export',ico('down')+t('ייצוא','Export'),'accent'):'')+
    btn('language',t('EN','עב'),'lang',t('lang="en" aria-label="Switch to English"','lang="he" aria-label="מעבר לעברית"'))+'</div>';
}
function gate(){
  return '<section class="gate"><div class="seal">'+ico('wave')+'</div><small class="eyebrow">'+
    t('בדיקה עיוורת','Blind review')+' · '+set.samples.length+' '+t('דגימות','samples')+'</small>'+
    '<h1>'+t('אילו קולות נשמעים?','Which voices can you hear?')+'</h1>'+
    '<p>'+t('האזינו לכל קטע ובחרו תווית אנונימית לכל קול. אם כמה אנשים מדברים בו־זמנית, בחרו כמה תוויות. התמליל ותחזיות המודל מוסתרים.',
      'Listen to each clip and assign an anonymous label to each voice. Choose several labels for overlapping voices. Transcripts and model predictions are hidden.')+'</p>'+
    '<aside>'+ico('shield')+'<span>'+(server?t('קטעי השמע נפתחים לפי בקשה דרך השירות המקומי במחשב.','Clips open on request through the local service on this computer.'):
      t('בחרו במכשיר קובץ WAV מקורי. השמע ייבדק בדפדפן בלבד.','Choose an original WAV file from this device. Audio is checked in the browser.'))+' '+
      t('העמוד אינו שומר הקלטות או תשובות בדפדפן. כדי להמשיך בהמשך, יש לייצא את הסימונים לפני הסגירה.',
        'The page does not persist recordings or answers in the browser. Export your work before closing to resume later.')+'</span></aside>'+
    '<label class="permission"><input type="checkbox" id="permission" autocomplete="off">'+
      t('יש לי רשות להאזין להקלטות האלה ולסמן את הקולות.','I have permission to listen to these recordings and label the voices.')+'</label>'+
    btn('begin',t('כניסה לבדיקה','Start review')+ico(en?'next':'back'),'accent','disabled')+'</section>';
}
function navigator(){
  const n=samples.length,sample=item();
  return '<section id="progress"><div class="row"><div><small class="eyebrow">'+t('בדיקה עיוורת','Blind review')+
    ' · '+bdi('#e-'+sample.anchor)+'</small><h1>'+t('דגימה','Sample')+' '+bdi(pad(index+1)+' / '+pad(n))+'</h1></div>'+
    '<div class="move">'+tool('prev',en?'back':'next',t('דגימה קודמת','Previous sample'),'',disabled(index===0))+
    '<select id="sample" aria-label="'+t('בחירת דגימה','Choose sample')+'">'+samples.map((r,i)=>
      '<option value="'+i+'"'+(i===index?' selected':'')+'>'+pad(i+1)+' · '+stateTitle(status(r,set.samples[i]))+'</option>').join('')+'</select>'+
    tool('next',en?'next':'back',t('דגימה הבאה','Next sample'),'',disabled(index===n-1))+'</div></div>'+
    '<div class="totals">'+stats(samples)+'</div></section>';
}
function renderPlayer(){
  if(!$('#player'))return;
  const clip=item(),reuse=!!original&&originalPart===clip.media;
  const label=loading?t('בודקים…','Checking…'):server||reuse?t('טעינת קטע','Load clip'):t('בחירת WAV','Choose WAV');
  const details=pcm?t('קטע מקור נבדק','Source clip checked'):
    server?t('השירות המקומי בודק את קובץ המקור.','The local service checks the source file.'):
    t('נדרש קובץ WAV מקורי מסוג PCM16 בגודל עד 128 MiB.','Use the original PCM16 WAV up to 128 MiB.');
  $('#player').innerHTML='<div class="player-head"><span>'+ico(pcm?'shield':'wave')+details+'</span>'+
    (!pcm?btn('load',label,'line',disabled(loading)):'')+(!server&&(reuse||pcm)&&!loading?
      btn('other',t('בחירה אחרת','Change file'),'link'):'')+'</div>'+
    '<div class="strip"><canvas id="wave" width="1260" height="220" aria-hidden="true"></canvas>'+
    '<input id="playhead" type="range" min="0" max="'+clip.durationMs+'" step="1" dir="ltr" value="'+cursor+'" '+
      'aria-label="'+t('מיקום ההשמעה','Playhead')+'"></div>'+
    '<div class="transport"><div>'+btn('play','','solid','id="play" '+disabled(!pcm))+
    tool('whole','repeat',t('השמעת הקטע המלא','Play whole clip'),'',disabled(!pcm))+
    '</div><bdi id="clock" dir="ltr"></bdi></div>'+
    (clip.sourceDurationMs>clip.durationMs?'<p class="caution">'+t('מוצגות 22 השניות הראשונות. החלק הנותר יישאר ללא סימון.',
      'Only the first 22 seconds are available. The rest will remain unlabelled.')+'</p>':'');
  showPlayer();
}
function formFields(){
  const bound=(key,name)=>'<div class="unit"><label for="'+key+'">'+name+' · '+t('מ״ש','ms')+'</label><div>'+
    '<input id="'+key+'" dir="ltr" type="number" inputmode="numeric" autocomplete="off" min="0" max="'+item().durationMs+'" step="1" value="'+
    (draft[key]??'')+'">'+btn('mark',t('כאן','Here'),'','data-value="'+key+'" aria-label="'+name+' · '+t('במיקום ההשמעה','At playhead')+'"')+'</div></div>';
  return '<section class="bounds">'+bound('startMs',t('התחלה','Start'))+bound('endMs',t('סיום','End'))+'</section>';
}
function choices(){
  const labels=flagNames(),values=[1,.9,.75,.5,.25,0];
  if(draft.confidence!==null&&!values.includes(draft.confidence))values.push(draft.confidence);
  const cap=roster.length===codes.length;
  return '<div class="row"><h2>'+t('קולות בטווח','Voices in selection')+'</h2>'+
    btn('manage',t('ניהול','Manage'),'link',disabled(!roster.length))+'</div>'+
    '<p>'+t('בחרו יחד את כל הקולות שנשמעים בו־זמנית.','Select all voices speaking at the same time.')+'</p>'+
    '<div class="voices">'+roster.map(v=>btn('voice',bdi(v),'voice','data-value="'+v+'" '+pressed(draft.voices.includes(v)))).join('')+
      btn('add',ico('plus')+t('הוספה ובחירה','Add and select'),'add',disabled(cap))+'</div>'+
    '<div class="flags">'+flags.map(key=>btn('flag',labels[key],'flag','data-value="'+key+'" '+pressed(draft[key]))).join('')+'</div>'+
    '<label for="confidence">'+t('מידת הביטחון בסימון','Confidence in this label')+'</label>'+
    '<select id="confidence"><option value="">'+t('בחירת אחוז','Choose a percentage')+'</option>'+
      values.sort((a,b)=>b-a).map(n=>'<option value="'+n+'"'+(draft.confidence===n?' selected':'')+'>'+
      Math.round(n*10000)/100+'%</option>').join('')+'</select>'+
    '<p id="feedback"></p><div class="commit">'+btn('save',ico('check')+(edit<0?t('שמירת טווח','Save span'):t('עדכון טווח','Update span')),
      'accent','aria-keyshortcuts="Control+Enter Meta+Enter" aria-describedby="feedback"')+
    btn('discard',t('ביטול עריכה','Discard edits'),'line')+
    (edit>=0?btn('delete',t('הסרת טווח','Remove span'),'danger'):'')+'</div>'+
    '<div class="row advance">'+btn('skip',t('דילוג','Skip sample'),'link',disabled(!!row().spans.length))+
    btn('advance',t('הדגימה הבאה','Next sample')+ico(en?'next':'back'),'line',disabled(index===samples.length-1))+'</div>';
}
function coverage(){
  const source=item(),list=row().spans;
  const all=gaps(list,source.sourceDurationMs),available=gaps(list,source.durationMs);
  const total=list.reduce((sum,s)=>sum+s.endMs-s.startMs,0);
  const title=t('כיסוי הסימון','Label coverage');
  const flag=flagNames();
  const entries=list.map((s,i)=>({at:s.startMs,html:btn('edit',timing(s)+'<span>'+
    [...s.voices.map(bdi),...flags.filter(k=>s[k]).map(k=>flag[k])].join(' + ')+' · '+bdi((Math.round(s.confidence*100))+'%')+
    '</span>'+ico('edit'),'span','data-value="'+i+'" '+pressed(edit===i))}));
  for(const [i,gap] of available.entries())entries.push({at:gap.startMs,html:
    btn('gap',timing(gap)+'<span>'+t('טרם סומן','Unlabelled')+'</span>'+ico('plus'),'gap','data-value="'+i+'"')});
  return '<div class="row"><h2>'+title+'</h2>'+bdi(ms(total)+' / '+ms(source.sourceDurationMs))+'</div>'+
    '<progress aria-label="'+title+'" value="'+total+'" max="'+source.sourceDurationMs+'"></progress>'+
    '<p>'+(all.length?t('טווחים פתוחים נשארים ללא סימון. כדי לציין שאין דיבור, סמנו זאת במפורש.',
      'Gaps stay unlabelled. Mark no speech explicitly where appropriate.'):
      t('הקטע כולו סומן. אפשר לבחור טווח לתיקון.','Fully labelled. Choose any span to edit.'))+'</p>'+
    '<div class="ledger">'+entries.sort((a,b)=>a.at-b.at).map(x=>x.html).join('')+'</div>';
}
function footer(){
  return '<footer><details><summary>'+t('הסבר וקיצורי מקשים','Instructions and shortcuts')+'</summary>'+
    '<p>'+t('השתמשו באותה תווית לאורך ההקלטה. גבולות הטווחים במילישניות מתחילת הדגימה. סמנו חפיפה בטווח אחד עם כמה קולות. אפשר לשלב קול לא מזוהה עם קול מוכר. קול מרחוק כולל לדוגמה קול מטלפון.',
      'Use the same label throughout this recording. Times are milliseconds from sample start. Mark overlap in one span with multiple voices. An unknown voice may accompany a known one. Remote includes voices from a phone.')+'</p>'+
    '<p>'+t('הזיזו את המחוון ובחרו ״כאן״ או השתמשו בסוגריים מרובעים לסימון הגבולות. ערכו מספרים לדיוק של מילישנייה.',
      'Move the playhead and choose Here or use the square brackets to set start and end. Edit the numbers to adjust by one millisecond.')+'</p>'+
    '<p>'+bdi('P')+' · '+t('השמעה והשהיה','Play and pause')+'　'+bdi('1–9')+' · '+t('קולות','Voices')+
    '　'+bdi('Ctrl + Enter')+' · '+t('שמירה','Save')+'</p></details>'+
    '<small>'+t('העבודה נשמרת בזיכרון הלשונית בלבד. יצאו קובץ לפני הסגירה.',
      'Work stays in this tab’s memory. Export a file before closing.')+'</small>'+
    btn('reset',t('סיום וניקוי','Finish and clear'),'link')+'</footer>';
}
function render(){
  heading();
  if(!consent){main.innerHTML=gate();return}
  main.innerHTML=navigator()+'<div class="grid"><div class="deck"><section id="player"></section>'+formFields()+
    '</div><section id="choices">'+choices()+'</section><section id="coverage">'+coverage()+'</section></div>'+footer();
  renderPlayer();syncForm();
}
function message(){
  if(!pcm)return t('טענו את קטע המקור לפני שמירת סימון.','Load the source clip before saving.');
  if(!dirty)return edit<0?t('טרם נשמר סימון לטווח הזה.','Selection not yet saved.'):t('טווח שמור. אפשר לערוך את הסימון.','Saved span. Edit the selection to update it.');
  if(!interval(draft,item().durationMs))return t('ההתחלה חייבת להיות לפני הסיום בגבולות הקטע.','Start must precede end within the clip.');
  if(row().spans.some((s,i)=>i!==edit&&s.startMs<draft.endMs&&draft.startMs<s.endMs))
    return t('יש חפיפה עם טווח שמור. סמנו כמה קולות באותו טווח.','Intersects a saved span. Select multiple voices in one interval.');
  if(edit===-1&&row().spans.length>=spanLimit)return t('אפשר לסמן עד 64 טווחים בדגימה.','Up to 64 spans per sample.');
  if(!draft.nonSpeech&&!draft.unknown&&!draft.voices.length)return t('בחרו קול, קול לא מזוהה או ללא דיבור.','Select a voice, unknown voice, or no speech.');
  if(draft.confidence===null)return t('יש לבחור מידת ביטחון.','Choose confidence.');
  if(!legalSpan(draft,item().durationMs,roster))return t('בדקו את הסימון.','Check the label.');
  return '';
}
function syncForm(){
  if(!consent||!$('#choices'))return;
  const reason=message();
  $('#feedback').textContent=reason||t('שינויים שטרם נשמרו','Unsaved changes');
  $('[data-act="save"]').disabled=!!reason;
  $('[data-act="discard"]').disabled=!dirty;
  for(const element of document.querySelectorAll('.voice,.flag')){
    const v=element.dataset.value;
    element.setAttribute('aria-pressed',String(element.classList.contains('flag')?draft[v]:draft.voices.includes(v)));
  }
  wave();
}

function clean(){
  if(!dirty)return true;
  notify(t('שמרו או בטלו את העריכה הנוכחית לפני המעבר.','Save or discard your edits before continuing.'));
  $('#feedback').scrollIntoView({block:'nearest'});return false;
}
function move(n){
  if(!clean()||n<0||n>=samples.length)return;
  clearAudio();index=n;nextGap();render();
  $('#sample').focus({preventScroll:true});window.scrollTo(0,0);
}
function chooseVoice(code){
  if(!roster.includes(code))return;
  dirty=true;draft.nonSpeech=false;
  if(draft.voices.includes(code))draft.voices=draft.voices.filter(v=>v!==code);
  else draft.voices.push(code);
  draft.voices.sort();syncForm();
}
function chooseFlag(key){
  if(!flags.includes(key))return;
  dirty=true;draft[key]=!draft[key];
  if(draft.nonSpeech&&key==='nonSpeech'){
    draft.voices=[];draft.unknown=false;draft.remote=false;
  }
  if(draft[key]&&(key==='unknown'||key==='remote'))draft.nonSpeech=false;
  syncForm();
}
function boundary(key,value){
  if(!['startMs','endMs'].includes(key))return;
  stop();dirty=true;draft[key]=value;
  if(document.activeElement!==$('#'+key))$('#'+key).value=value??'';
  syncForm();
}
function save(){
  if(message())return;
  const saved={...draft,voices:[...draft.voices]};
  const entry=row();entry.skipped=false;
  if(edit>=0)entry.spans[edit]=saved;else entry.spans.push(saved);
  entry.spans.sort((a,b)=>a.startMs-b.startMs);
  stop();nextGap();cursor=draft.startMs;render();
  notify(t('הטווח נשמר בלשונית.','Span saved in this tab.'));
  const target=status(entry,item())==='saved'?($('[data-act="advance"]:enabled')||$('[data-act="export"]')):$('#startMs');
  target.focus({preventScroll:true});
}
function popup(name,title,content){
  stop();pending=null;
  dialog.dataset.mode=name;
  dialog.innerHTML='<h2 id="title" tabindex="-1">'+title+'</h2>'+content+
    '<div class="dialog-end">'+btn('close',t('חזרה','Back'),'line')+'</div>';
  if(!dialog.open)dialog.showModal();
  $('#title').focus();
}
function close(){
  dialog.close();dialog.replaceChildren();pending=null;dialog.dataset.mode='';
}
function used(code){
  return draft.voices.includes(code)||samples.some(s=>s.spans.some(span=>span.voices.includes(code)));
}
function manage(){
  popup('roster',t('תוויות אנונימיות','Anonymous labels'),
    '<p>'+t('אפשר להסיר רק תוויות שאינן בשימוש. להסרת תווית קיימת יש קודם לעדכן את כל הטווחים שמשתמשים בה.',
      'Only unused labels can be removed. To retire a label, first update every span using it.')+'</p>'+
    '<div class="roster">'+roster.map(v=>btn('retire',bdi(v)+' · '+(used(v)?t('בשימוש','In use'):t('הסרה','Remove')),
      'line','data-value="'+v+'" '+disabled(used(v)))).join('')+'</div>');
}
function exportPreview(){
  if(!clean())return;
  popup('export',t('בדיקת הקובץ לייצוא','Review export'),
    '<div class="totals">'+stats(samples)+'</div><p>'+
      t('הקובץ גלוי וכולל תוויות, זמנים, מזהי דגימות וטווחים שלא סומנו. אין בו שמע או תמליל. שמרו אותו במקום פרטי.',
        'This plaintext file contains labels, times, sample references and unlabelled intervals. It contains no audio or transcript. Keep it private.')+'</p>'+
      btn('download',ico('down')+t('הורדת JSON','Download JSON'),'accent'));
}
function download(){
  if(dialog.dataset.mode!=='export'||dirty)return;
  const saved=JSON.stringify(exportData())+'\n';
  const url=URL.createObjectURL(new Blob([saved],{type:'application/json'}));
  const link=document.createElement('a');link.href=url;link.download='Atlas-annotations.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),10000);close();
}
async function resume(file){
  if(!consent||!clean())return;
  const expected=serial;
  try{
    need(file.size>0&&file.size<=8*1024*1024);
    const candidate=readDraft(JSON.parse(await file.text()));
    if(!consent||dirty||serial!==expected||dialog.open)return;
    popup('resume',t('המשך מסימונים קיימים','Resume annotations'),
      '<div class="totals">'+stats(candidate.samples)+'</div><p>'+
      t('הדגימות תואמות. אישור יחליף את כל הסימונים בלשונית הזאת בתוכן הקובץ.',
        'Sample signatures match. Continuing replaces all work in this tab with the selected file.')+'</p>'+
      btn('replace',t('החלפה והמשך','Replace and resume'),'accent'));
    pending=candidate;
  }catch{notify(t('הקובץ שגוי או נוצר עבור דגימות אחרות. הסימונים לא שונו.',
    'Invalid file or different samples. Your annotations are unchanged.'))}
}
function openRange(key,n){
  if(!clean())return;
  stop();
  if(key==='edit')pick(0,0,n);
  else{
    const gap=gaps(row().spans,item().durationMs)[n];
    if(!gap)return;
    pick(gap.startMs,gap.endMs);
  }
  cursor=draft.startMs;render();$('#startMs').focus();
}
function confirmRemoval(){
  if(edit<0)return;
  popup('delete',t('הסרת טווח','Remove span'),
    '<p>'+timing(row().spans[edit])+'</p><p>'+t('הטווח יחזור למצב שלא סומן.','This interval will return to unlabelled time.')+'</p>'+
    btn('remove',t('הסרה','Remove'),'danger'));
}
function reset(){
  close();clearAudio(true);consent=false;roster=[];samples=fresh();index=0;edit=-1;draft=null;dirty=false;
  $('#audio-file').value='';$('#resume-file').value='';notify('');render();$('#permission').focus();
}
function action(element){
  const {act,value}=element.dataset;
  notify('');
  if(act==='language'){
    en=!en;
    const allowed=$('#permission')?.checked;
    render();if(allowed){$('#permission').checked=true;$('[data-act="begin"]').disabled=false}
    $('.lang').focus({preventScroll:true});return;
  }
  if(act==='begin'&&!consent&&$('#permission').checked){consent=true;nextGap();render();$('[data-act="load"]').focus();return}
  if(!consent)return;
  switch(act){
    case 'load':
      if(server||original&&originalPart===item().media)load();else $('#audio-file').click();
      return;
    case 'other':stop();$('#audio-file').click();return;
    case 'play':play();return;
    case 'whole':play(true);return;
    case 'mark':boundary(value,cursor);return;
    case 'prev':move(index-1);return;
    case 'next':case 'advance':move(index+1);return;
    case 'skip':
      if(!clean()||row().spans.length)return;
      row().skipped=true;
      if(index+1<samples.length)move(index+1);else{render();notify(t('הדגימה דולגה.','Sample skipped.'))}
      return;
    case 'add':{
      const id=codes.find(code=>!roster.includes(code));if(!id)return;
      roster.push(id);roster.sort();
      $('#choices').innerHTML=choices();chooseVoice(id);
      $('.voice[data-value="'+id+'"]').focus({preventScroll:true});return;
    }
    case 'voice':chooseVoice(value);return;
    case 'flag':chooseFlag(value);return;
    case 'save':save();return;
    case 'edit':case 'gap':openRange(act,Number(value));return;
    case 'discard':
      stop();if(edit>=0)pick(0,0,edit);else nextGap();
      cursor=draft.startMs;render();$('#startMs').focus();return;
    case 'delete':confirmRemoval();return;
    case 'remove':
      if(dialog.dataset.mode!=='delete'||edit<0)return;
      close();row().spans.splice(edit,1);nextGap();cursor=draft.startMs;render();$('#startMs').focus();return;
    case 'manage':manage();return;
    case 'retire':
      if(dialog.dataset.mode!=='roster'||used(value))return;
      roster=roster.filter(v=>v!==value);$('#choices').innerHTML=choices();syncForm();
      if(roster.length)manage();else{close();$('[data-act="add"]').focus()}
      return;
    case 'export':exportPreview();return;
    case 'download':download();return;
    case 'resume':if(clean()){stop();$('#resume-file').click()}return;
    case 'replace':{
      if(!pending||dialog.dataset.mode!=='resume'||dirty)return;
      samples=pending.samples;roster=pending.labels;close();clearAudio(true);
      const first=samples.findIndex((r,i)=>['pending','partial'].includes(status(r,set.samples[i])));
      move(Math.max(0,first));notify(t('הסימונים נטענו.','Annotations loaded.'));return;
    }
    case 'reset':
      popup('reset',t('ניקוי הלשונית','Clear this tab'),
        '<p>'+t('הקלטות המקור לא ישתנו. כל הסימונים שלא ייצאתם יאבדו.','Source recordings stay unchanged. All unexported work will be lost.')+
        '</p>'+btn('clear',t('ניקוי הכול','Clear all'),'danger'));return;
    case 'clear':if(dialog.dataset.mode==='reset')reset();return;
    case 'close':close();return;
  }
}
document.addEventListener('click',event=>{
  const button=event.target.closest('button[data-act]');
  if(button&&!button.disabled)action(button);
  if(event.target.id==='wave'){
    const box=event.target.getBoundingClientRect();
    seek((event.clientX-box.left)/box.width*item().durationMs);
  }
});
document.addEventListener('input',event=>{
  const target=event.target;
  if(!consent)return;
  if(target.id==='playhead')seek(target.valueAsNumber);
  if(['startMs','endMs'].includes(target.id))boundary(target.id,Number.isFinite(target.valueAsNumber)?target.valueAsNumber:null);
});
document.addEventListener('change',event=>{
  const el=event.target;
  if(el.id==='permission'){$('[data-act="begin"]').disabled=!el.checked;return}
  if(!consent)return;
  if(el.id==='sample'){const next=Number(el.value);el.value=String(index);move(next)}
  if(el.id==='confidence'){draft.confidence=el.value===''?null:Number(el.value);dirty=true;syncForm()}
  if(el.id==='audio-file'||el.id==='resume-file'){
    const file=el.files?.[0];el.value='';if(!file)return;
    if(el.id==='audio-file'&&!server)load(file);else if(el.id==='resume-file')resume(file);
  }
});
document.addEventListener('keydown',e=>{
  if(!consent||dialog.open||e.repeat||e.isComposing||e.altKey)return;
  if(e.metaKey||e.ctrlKey){
    if(e.key==='Enter'){e.preventDefault();save()}
    return;
  }
  if(e.target.matches('select,input:not([type=range])'))return;
  if(e.code==='KeyP'){e.preventDefault();play();return}
  if(e.code==='BracketLeft'||e.code==='BracketRight'){
    e.preventDefault();boundary(e.code==='BracketLeft'?'startMs':'endMs',cursor);return;
  }
  if(/^[1-9]$/.test(e.key)&&roster.includes(codes[Number(e.key)-1])){
    e.preventDefault();chooseVoice(codes[Number(e.key)-1]);
  }
});
dialog.addEventListener('cancel',e=>{e.preventDefault();close()});
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()});
window.addEventListener('pagehide',()=>clearAudio(true));
window.addEventListener('pageshow',e=>{if(e.persisted&&consent){renderPlayer();syncForm()}});
render();
})();
