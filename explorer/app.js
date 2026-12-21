function drawer(open){
 S.drawer=open;document.body.classList.toggle('sheet',open);
 if(open||phone())document.body.classList.remove('panelclosed');
 caption();
}
function refresh(keep=false){
 active();renderTop();reader(keep);readClock();drawSoon();
}
function resetSelection(){
 Object.assign(S,{selection:null,route:null,trace:false,around:null,hover:null,filter:'',max:18,trail:[]});
 $('#tip').hidden=true;
}
function overview(keepTime=false){
 pause();stopAudio();resetSelection();
 Object.assign(S,{tab:'topics',mode:'map',voice:null,subtitles:null});
 if(!keepTime){S.span=0;S.point=d.end;startChrono()}
 drawer(false);fit();refresh();
}
function openNode(n,back=false){
 if(!n)return;
 if($('#modal').open)$('#modal').close();
 pause();stopAudio();S.hover=null;$('#tip').hidden=true;
 if(S.trace&&S.selection){
  if(S.selection===n)return say(t('Choose a different endpoint.','בחרו נקודת סיום אחרת.'));
  const list=pathBetween(S.selection,n);
  if(!list)return say(t('No recorded path in this time window.','אין מסלול מתועד בטווח הנבחר.'));
  S.route=list;S.trace=false;S.around=null;drawer(true);fitMany(list.map(v=>v.n));refresh();return;
 }
 if(!n.active){S.voice=null;S.point=d.end;S.span=0;startChrono();active()}
 const trace=S.trace;
 if(!back&&S.selection!==n){
  S.trail.push({id:S.selection?.id,mode:S.mode,tab:S.tab,voice:S.voice,point:S.point,span:S.span,cam:{...cam},filter:S.filter,max:S.max,bookScroll:$('#folio').scrollTop});
  if(S.trail.length>35)S.trail.shift();
 }
 Object.assign(S,{selection:n,mode:'map',tab:n.kids.length?'topics':n.cards.length?'insights':'sources',max:18,route:null,around:null,filter:''});
 S.trace=trace;drawer(!trace);
 if(!trace)focusNode(n);
 refresh();
}
function back(){
 pause();stopAudio();
 if(S.route||S.trace||S.around){
  Object.assign(S,{route:null,trace:false,around:null});
  if(S.selection)focusNode(S.selection);else fit();refresh();return;
 }
 const old=S.trail.pop();
 if(!old){overview(true);return}
 const {id,cam:prior,bookScroll,...state}=old;
 Object.assign(S,state,{selection:at(id)||null,hover:null});
 transition(prior.x,prior.y,prior.z);drawer(!!id);startChrono();refresh();
 if(S.mode==='library')$('#folio').scrollTop=bookScroll;
}
function mode(k){
 pause();stopAudio();resetSelection();
 S.mode=k;S.voice=null;S.tab=k==='library'?'insights':'topics';
 if(k==='library'){bookLimit=32;lastBook=null;$('#folio').scrollTop=0;document.body.classList.remove('panelclosed')}
 fit();drawer(false);refresh();
}
function routeStart(){
 if(S.trace||S.route){S.trace=false;S.route=null;refresh();return}
 pause();S.trace=true;S.around=null;fit();drawer(false);refresh();
}
function selectTab(k){S.tab=k;S.max=18;S.filter='';reader()}
function changeLanguage(){
 he=!he;
 document.documentElement.dir=he?'rtl':'ltr';document.documentElement.lang=he?'he':'en';
 formats();startChrono();refresh(true);
}
function action(key,id){
 const n=at(id);
 switch(key){
  case 'home':overview(true);break;
  case 'subtitles':S.subtitles=!S.subtitles;renderTop();subtitles();break;
  case 'arrange':bookState=id;bookLimit=32;$('#folio').scrollTop=0;folio();break;
  case 'continueBook':bookLimit+=32;folio();break;
  case 'clearVoice':S.voice=null;refresh();break;
  case 'mode':mode(id);break;
  case 'voice':{
   const selected=id===''?null:Array.from(d.voices.keys())[Number(id)];
   S.voice=S.voice===selected?null:selected;
   S.max=18;refresh();break;
  }
  case 'open':openNode(n);break;
  case 'tab':selectTab(id);break;
  case 'more':S.max+=22;reader(true);break;
  case 'back':back();break;
  case 'language':changeLanguage();break;
  case 'fit':arrange(d,d.w/d.h);fit();break;
  case 'plus':zoomAt(1.6,undefined,undefined,true);break;
  case 'minus':zoomAt(1/1.6,undefined,undefined,true);break;
  case 'route':routeStart();break;
  case 'focus':if(S.selection)focusNode(S.selection);drawer(false);break;
  case 'sheet':drawer(!S.drawer);break;
  case 'side':document.body.classList.toggle('panelclosed');break;
  case 'find':pause();search();break;
  case 'help':case 'status':pause();help(key==='status');break;
  case 'dismiss':$('#modal').close();break;
  case 'date':jumpClock();break;
  case 'dateGo':dateGo();break;
  case 'alltime':S.voice=null;S.span=0;S.point=d.end;startChrono();refresh();break;
  case 'end':case 'first':if($('#modal').open)$('#modal').close();pause();scrub(key==='first'?d.start:d.end);break;
  case 'play':play();break;
  case 'seek':if(n){pause();scrub(n.time);if(n!==S.selection)openNode(n);drawer(false)}break;
  case 'similar':if(n){
   if(S.selection!==n)openNode(n);
   S.around=nearest(n);fitMany([n,...S.around.map(o=>o.row)]);reader();drawSoon();
  }break;
  case 'listen':listen(n);break;
  case 'stopAudio':stopAudio();break;
 }
}
function wirePointer(){
 const touches=new Map();
 let drag=null,pinch=null;
 function local(e){
  const b=sky.getBoundingClientRect();return {x:e.clientX-b.left,y:e.clientY-b.top};
 }
 function hover(n,point){
  const tip=$('#tip');
  if(S.hover!==n){S.hover=n;drawSoon();sky.classList.toggle('ready',!!n)}
  if(!n){tip.hidden=true;return}
  const p=n.type==='source'?clockLabel(n.time):n.hits+' '+t('excerpts','קטעים');
  tip.innerHTML=bdi(nameOf(n,65))+'<small>'+kind(n)+' · '+p+'</small>';
  tip.hidden=false;
  tip.style.left=clamp(point.x+15,5,view.w-tip.offsetWidth-6)+'px';
  tip.style.top=(point.y+tip.offsetHeight+20>view.h?Math.max(5,point.y-tip.offsetHeight-12):point.y+16)+'px';
 }
 sky.addEventListener('wheel',e=>{
  if(!d||S.mode==='voices')return;
  e.preventDefault();const {x,y}=local(e);hover(null);
  zoomAt(Math.exp(-clamp(e.deltaY,-150,150)*(e.ctrlKey?.012:.0028)),x,y);
 },{passive:false});
 sky.addEventListener('pointerdown',e=>{
  if(!d||e.button!==0)return;
  sky.setPointerCapture(e.pointerId);
  view.tween=null;
  const p=local(e);touches.set(e.pointerId,p);
  if(S.mode==='voices'){
   const q=voiceAt(p);
   if(q?.row)openNode(q.row);
   else if(q){pause();scrub(d.start+q.frac*(d.end-d.start))}
   return;
  }
  const n=pick(p.x,p.y,e.pointerType!=='mouse');
  drag={x:p.x,y:p.y,n,before:{...cam},begin:n?[n.x,n.y]:null,moved:false,pointer:e.pointerId};
  if(touches.size>1){drag=null;pinch=null}
  hover(null);
 });
 sky.addEventListener('pointermove',e=>{
  if(!d)return;
  const p=local(e);
  if(S.mode==='voices'){
   if(wheelData){wheelData.hover=voiceAt(p);sky.classList.toggle('ready',!!wheelData.hover?.row);drawSoon()}
   return;
  }
  if(!touches.has(e.pointerId)){
   if(e.pointerType==='mouse')hover(pick(p.x,p.y),p);
   return;
  }
  touches.set(e.pointerId,p);
  if(touches.size===2){
   const [a,b]=[...touches.values()],dist=Math.max(5,Math.hypot(a.x-b.x,a.y-b.y));
   if(pinch)zoomAt(dist/pinch,(a.x+b.x)/2,(a.y+b.y)/2);
   pinch=dist;return;
  }
  if(!drag||touches.size!==1)return;
  const dx=p.x-drag.x,dy=p.y-drag.y;
  if(!drag.moved&&Math.hypot(dx,dy)<5)return;
  drag.moved=true;sky.classList.add('drag');
  const r=view.s*cam.z;
  if(!view.lens&&drag.n?.type==='topic'&&e.pointerType!=='touch')moveGroup(drag.n,drag.begin[0]+dx/r,drag.begin[1]+dy/r);
  else{cam.x=drag.before.x-dx/r;cam.y=drag.before.y-dy/r}
  drawSoon();
 });
 function finish(e){
  if(!touches.has(e.pointerId))return;
  touches.delete(e.pointerId);
  const current=drag;drag=null;pinch=null;
  sky.classList.remove('drag');
  if(!current||current.pointer!==e.pointerId)return;
  if(e.type==='pointercancel'&&current.moved){
   Object.assign(cam,current.before);
   if(!view.lens&&current.n?.type==='topic')moveGroup(current.n,...current.begin);
   drawSoon();return;
  }
  if(!current.moved&&e.type==='pointerup'){
   if(current.n)openNode(current.n);
   else if(S.drawer&&phone())drawer(false);
   else if(S.selection&&!S.trace)overview(true);
  }
 }
 for(const k of ['pointerup','pointercancel','lostpointercapture'])sky.addEventListener(k,finish);
 sky.addEventListener('pointerleave',()=>{hover(null);if(wheelData){wheelData.hover=null;drawSoon()}});
 sky.addEventListener('dblclick',e=>{const {x,y}=local(e);if(!pick(x,y))fit()});
 $('#content').addEventListener('pointerover',e=>{
  const row=e.target.closest('[data-act=open]');
  if(row&&e.pointerType==='mouse'){S.hover=at(row.dataset.id);drawSoon()}
 });
 $('#content').addEventListener('pointerout',e=>{if(e.target.closest('[data-act=open]')){S.hover=null;drawSoon()}});
}
function setup(){
 wirePointer();wireTime();
 document.addEventListener('click',e=>{
  if(!d)return;
  const el=e.target.closest('[data-act]');
  if(el)action(el.dataset.act,el.dataset.id);
  if(e.target===$('#modal')){
   const b=e.target.getBoundingClientRect();
   if(e.clientX<b.left||e.clientX>b.right||e.clientY<b.top||e.clientY>b.bottom)e.target.close();
  }
 });
 document.addEventListener('change',e=>{
  const el=e.target;
  if(el.id==='cardfilter'){S.filter=el.value;S.max=18;$('#folio').scrollTop=0;reader();$('#cardfilter')?.focus({preventScroll:true})}
  if(el.id==='window'){S.span=+el.value;scrub(S.point)}
  if(el.id==='speed')S.rate=+el.value;
 });
 document.addEventListener('keydown',e=>{
  if(!d)return;
  if($('#modal').open){if(e.target.id==='query')queryKey(e);return}
  if((e.metaKey||e.ctrlKey)&&e.key.toLowerCase()==='k'){e.preventDefault();pause();search();return}
  if(e.target.matches('input,textarea,select,audio'))return;
  if(e.key==='Escape'){if(phone()&&S.drawer)drawer(false);else back()}
  if(e.key===' '&&!e.target.closest('button,a')){e.preventDefault();play()}
  if(e.metaKey||e.altKey||e.ctrlKey)return;
  if(e.key==='0')fit();
  if(e.key==='+'||e.key==='=')zoomAt(1.5,undefined,undefined,true);
  if(e.key==='-')zoomAt(.67,undefined,undefined,true);
  if(e.key==='/'){e.preventDefault();pause();search()}
 });
 document.addEventListener('visibilitychange',()=>{if(document.hidden){pause();stopAudio()}else if(appLive)sync()});
 new ResizeObserver(()=>{if(d){resizeMap();paintTimeline()}}).observe($('#stage'));
}
function loadMap(raw){
 lastBook=null;lastLine='reset';wheelData=null;$('#folio').replaceChildren();
 const old=d,following=!old||S.point>=old.end-1;
 const id=S.selection?.id;
 const current=graph(raw);
 if(old){stopAudio();S.route=null;S.around=null;S.trace=false;S.hover=null;S.trail=[];$('#tip').hidden=true}
 d=current;
 for(const [i,v] of Array.from(d.voices.values()).entries())v.color=speakerColors[i%speakerColors.length];
 formats();S.selection=at(id)||null;
 if(!d.voices.has(S.voice))S.voice=null;
 S.point=following?d.end:clamp(S.point,d.start,d.end);
 active();
 if(S.selection&&!S.selection.active)S.selection=null;
 resizeMap(true);
 if(S.selection)focusNode(S.selection,true);
 startChrono();renderTop();reader();
 if($('#query'))matches();
 if(old)say(t('Local graph updated','הגרף המקומי עודכן'));
}
let fetching=false;
async function sync(){
 if(fetching||document.hidden)return;
 fetching=true;
 const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),20000);
 try{
  const hdr={'X-Atlas-Map':'1'};
  if(liveTag)hdr['If-None-Match']='"'+liveTag+'"';
  const res=await fetch('graph',{headers:hdr,cache:'no-store',signal:controller.signal,redirect:'error'});
  if(!res.ok)throw Error();
  const changed=!online;online=true;
  if(res.status!==204){
   const payload=await res.json();loadMap(payload.data);liveTag=payload.tag;
  }else if(changed)renderTop();
 }catch(err){
  if(!d)$('#content').textContent=t('The local graph is unavailable. Open the launcher to reconnect.','הגרף המקומי אינו זמין. הפעלת המשגר תחבר מחדש.');
  if(online||!d){online=false;renderTop()}
 }finally{clearTimeout(timer);fetching=false}
}
setup();
if(appLive){$('#content').textContent='Reading the local graph…';sync();setInterval(sync,3000)}
else loadMap(JSON.parse($('#data').textContent));
$('#data').remove();
