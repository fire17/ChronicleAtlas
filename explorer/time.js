let animation=0,lastTick=0,lastPanel=0,lastUI=0,stripCache=null;
const spans=[0,60000,300000,900000,3600000,6*3600000,86400000,7*86400000,30*86400000,365*86400000];
function durationLabel(s){
 return s===0?t('From start','מההתחלה'):s<3600000?(s/60000)+t(' min',' דק׳'):s<86400000?(s/36e5)+t(' hr',' שעות'):s===86400000?t('24 hours','יממה'):s===604800000?t('7 days','שבוע'):s===2592000000?t('30 days','חודש'):t('365 days','שנה');
}
function startChrono(){
 const range=$('#scrub');
 range.max=Math.max(1,d.end-d.start);range.step=1;
 range.setAttribute('aria-label',t('Time in recording','זמן בהקלטה'));
 $('#dial').title=t('Turn to move through time','סיבוב למעבר בזמן');
 $('#wall').title=t('Choose day and time','בחירת יום ושעה');
 $('#scaleMenu').innerHTML='<select id="window" aria-label="'+t('Time window','חלון זמן')+'">'+spans.map(n=>opt(n,durationLabel(n),S.span)).join('')+
  '</select><select id="speed" aria-label="'+t('Replay speed','מהירות שחזור')+'">'+[1,10,60,120,300,600,1200,2400].map(n=>opt(n,n+'×',S.rate)).join('')+'</select>'+
  btn('end',icon('end',14)+t('Latest','סוף'),'','',hint(t('Jump to the end','לסוף ההקלטה')));
 stripCache=null;
 readClock();
}
function readClock(){
 const k=$('#play'),after=S.point>=d.end;
 const name=S.playing?t('Pause replay','השהיה'):after?t('Replay from the start','שחזור מההתחלה'):t('Play through time','שחזור בזמן');
 if(k.title!==name){k.innerHTML=icon(S.playing?'pause':'play');k.title=name;k.setAttribute('aria-label',name)}
 $('#wall').textContent=when(S.point);$('#stamp').textContent=stamp(S.point);
 $('#scrub').value=Math.round(S.point-d.start);
 $('#scrub').setAttribute('aria-valuetext',stamp(S.point)+' '+when(S.point));
 $('#density').textContent=(S.selection?t('Selected citations','הפניות שנבחרו'):t('Conversation activity','פעילות בשיחה'));
 const n=S.span||d.end-d.start;
 $('#needle').style.transform='rotate('+((S.point-d.start)/n*360)+'deg)';
 paintTimeline();
 subtitles();
}
function paintTimeline(){
 const el=$('#chart'),[w,h]=scaleCanvas(el);
 if(!w||!h)return;
 const c=el.getContext('2d'),base=d.start,total=d.end-d.start;
 const pad=3,dx=w-pad*2,hi=h-19,axis=hi*.61;
 const bins=Math.max(22,Math.floor(dx/3.15)),pitch=dx/bins;
 const pos=tm=>pad+dx*clamp((tm-base)/total,0,1);
 const index=tm=>clamp(Math.floor((tm-base)/total*bins),0,bins-1);
 if(!stripCache||stripCache.bins!==bins||stripCache.voice!==S.voice||stripCache.node!==S.selection){
  const counts=new Uint32Array(bins),selected=new Uint32Array(bins);
  for(const s of d.sources)if(!S.voice||s.vm.has(S.voice))counts[index(s.time)]++;
  for(const r of S.selection?.refs||[])if(!S.voice||r.vm.has(S.voice))selected[index(r.time)]++;
  stripCache={bins,counts,peak:Math.max(1,...counts),voice:S.voice,node:S.selection,selected};
 }
 const {selected,counts,peak}=stripCache,[low,high]=bounds();
 c.clearRect(0,0,w,h);c.globalAlpha=1;
 const cursor=pos(high);
 c.fillStyle='#90c0e009';c.fillRect(pos(low),3,cursor-pos(low),hi-2);
 for(let i=0;i<bins;i++){
  const x=pad+pitch*i,now=x>=pos(low)-1&&x<cursor+1,hit=selected[i];
  const r=Math.max(1,Math.sqrt(counts[i]/peak)*(hi-5));
  c.fillStyle=hit?tone(S.selection):now?'#91bedb':'#394858';
  c.globalAlpha=hit?.99:S.selection?.44:now?.84:.73;
  c.beginPath();c.roundRect(x,axis-r*.6,Math.max(1.2,pitch*.62),r,1);c.fill();
 }
 c.globalAlpha=1;
 c.font='11px ui-monospace, Menlo, monospace';c.direction='ltr';c.textBaseline='bottom';
 const format=v=>total>=3600000*26?stamp(v):total<600000?when(v):when(v).slice(0,5);
 const labels=[base,d.end];
 const step=[10000,30000,60000,300000,900000,1800000,3600000,7200000,21600000,86400000,7*86400000,30*86400000,365*86400000].find(x=>x>=total/Math.max(2,Math.floor(w/75)))||total;
 for(let s=Math.ceil(base/step)*step;s<d.end;s+=step)if(pos(s)>59&&pos(s)<w-59)labels.push(s);
 for(const n of labels){
  c.textAlign=n===base?'left':n===d.end?'right':'center';c.fillStyle=n<high?'#b7c4d4':'#8994a6';
  c.fillText(format(n),pos(n),h);
 }
 c.lineWidth=1.45;c.strokeStyle='#f7cf91';c.beginPath();c.moveTo(cursor,1);c.lineTo(cursor,hi+3);c.stroke();
 ball(c,cursor,3.5,3.3,'#ffdc9e');
 if(low>base){c.globalAlpha=.5;c.lineWidth=1;c.beginPath();c.moveTo(pos(low),2);c.lineTo(pos(low),hi);c.stroke()}
 c.globalAlpha=1;
}
function scrub(value,immediate=true){
 if(S.mode==='map'&&S.subtitles==null){S.subtitles=true;renderTop()}
 const n=clamp(value,d.start,d.end);
 S.point=n;active();
 if(S.route?.some(s=>!s.n.active))S.route=null;
 if(S.selection&&!S.selection.active){
  S.selection=null;S.around=null;S.trace=false;
 }
 if(S.around)S.around=nearest(S.selection);
 drawSoon();
 const now=performance.now();
 if(immediate||now-lastUI>46){readClock();caption();lastUI=now}
 if(immediate||now-lastPanel>410){reader(true);lastPanel=now}
}
function pause(){
 if(animation)cancelAnimationFrame(animation);
 animation=0;S.playing=false;
 if(d)readClock();
}
function play(){
 if(S.playing){pause();scrub(S.point);return}
 if(d.end<=d.start)return;
 stopAudio();
 if(S.point>=d.end-1){if(S.mode==='map')overview(true);scrub(d.start)}
 S.playing=true;lastTick=performance.now();readClock();
 function step(now){
  if(!S.playing)return;
  const dt=clamp(now-lastTick,0,160);
  lastTick=now;
  const next=Math.min(d.end,S.point+dt*S.rate);
  if(next>=d.end){pause();scrub(d.end);return}
  scrub(next,false);animation=requestAnimationFrame(step);
 }
 animation=requestAnimationFrame(step);
}
function jumpClock(){
 pause();
 const days=new Set(d.sources.map(s=>asDay(s.time)));days.add(asDay(d.end));
 const today=asDay(S.point);
 days.add(today);
 modal('<h3>'+t('Jump to a moment','בחירת זמן')+'</h3>',
  '<div class="dateFields"><select id="datePick" aria-label="'+t('Date','תאריך')+'">'+Array.from(days).sort().map(v=>opt(v,v,today)).join('')+'</select>'+
  '<input id="timePick" aria-label="'+t('Time','שעה')+'" type="time" step="1" value="'+when(S.point)+'"></div>'+
  '<p>'+esc(d.zone)+' · '+clockLabel(d.start)+' – '+clockLabel(d.end)+'</p>'+
  btn('dateGo',t('Show moment','מעבר לרגע'),'','act primary')+'<div class="chips">'+btn('first',icon('rewind')+t('Start','התחלה'),'','chip')+btn('end',icon('end')+t('Latest','סוף'),'','chip')+'</div>');
}
function dateGo(){
 const day=$('#datePick').value,txt=$('#timePick').value;
 if(!day||!txt)return;
 const parse=(day,tm)=>Date.parse(day+'T'+tm+'Z');
 const want=parse(day,txt);
 if(!Number.isFinite(want))return;
 let cur=want;
 for(let j=0;j<3;j++)cur+=want-parse(asDay(cur),when(cur));
 if(asDay(cur)!==day||when(cur).slice(0,txt.length)!==txt.slice(0,8))return say(t('Check local time','בדקו את השעה המקומית'));
 $('#modal').close();scrub(cur);
}
function wireTime(){
 const knob=$('#dial');
 let pivot=null;
 const angle=e=>{
  const b=knob.getBoundingClientRect();
  return Math.atan2(e.clientY-b.top-b.height/2,e.clientX-b.left-b.width/2);
 };
 knob.addEventListener('pointerdown',e=>{pause();knob.setPointerCapture(e.pointerId);pivot=angle(e)});
 knob.addEventListener('pointermove',e=>{
  if(pivot==null||!knob.hasPointerCapture(e.pointerId))return;
  const pos=angle(e),delta=Math.atan2(Math.sin(pos-pivot),Math.cos(pos-pivot));
  pivot=pos;
  scrub(S.point+delta/TAU*(S.span||d.end-d.start),false);
 });
 knob.addEventListener('lostpointercapture',()=>{pivot=null;scrub(S.point)});
 knob.addEventListener('wheel',e=>{e.preventDefault();pause();scrub(S.point-Math.sign(e.deltaY)*(S.span||d.end-d.start)/180)},{passive:false});
 $('#scrub').addEventListener('input',e=>{pause();scrub(d.start+Number(e.target.value),false)});
 $('#scrub').addEventListener('change',()=>scrub(S.point));
 $('#scrub').addEventListener('keydown',e=>{
  if(!['ArrowLeft','ArrowRight','ArrowDown','ArrowUp'].includes(e.key))return;
  e.preventDefault();pause();scrub(S.point+(['ArrowRight','ArrowUp'].includes(e.key)?1:-1)*(e.shiftKey?60000:1000));
 });
}
