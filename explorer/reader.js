const speakerColors=['#77e0cf','#e9b3ff','#f4c375','#7ebaff','#f1988c','#90d490'];
function voiceColor(r){
 const a=Array.from(r.vm.entries()).sort((x,y)=>y[1]-x[1]);
 return a.length===1?d.voices.get(a[0][0])?.color||'#93a6ba':a.length>1?'#f6e1aa':'#7887a4';
}
function nameOf(n,limit=80){
 return n.type==='source'?shorten(n.title,limit):n.nav?shorten(n.parent?.title||n.title,limit):shorten(n.title,limit);
}
function nav(n,extra=''){
 return 'data-act="open" data-id="'+esc(n.id)+'" '+extra;
}
function pathName(n){
 return ancestors(n).filter(a=>a.type==='topic').map(a=>a.title).join(he?' ‹ ':' › ');
}
function renderTop(){
 const isVoice=S.mode==='voices';
 $('#zoom').hidden=isVoice;
 sky.setAttribute('aria-label',isVoice?t('Estimated voice activity by time','פעילות קולית משוערת לפי זמן'):t('Interactive view of topics and evidence','גרף נושאים ומקורות'));
 $('#status').dataset.state=!appLive?'file':online?'live':'lost';
 $('#status').innerHTML=t(!appLive?'Snapshot':online?'Live graph':'Offline',!appLive?'תמונת מצב':online?'גרף חי':'מנותק');
 $('#status').setAttribute('aria-label',$('#status').textContent);
 $('#find').innerHTML=icon('find')+'<span>'+t('Search topics and transcripts','חיפוש בנושאים ובתמלול')+'</span><kbd>⌘ K</kbd>';
 $('#find').setAttribute('aria-label',t('Search','חיפוש'));
 $('#modes').innerHTML=[['map','map',t('Map','מפה')],['library','book',t('Wiki','ויקי')],['voices','voices',t('Voices','קולות')]]
  .map(([key,im,label])=>btn('mode',icon(im)+label,key,'',pressed(S.mode===key)+' '+hint(label))).join('');
 $('#lang').textContent=t('עב','EN');
 $('#lang').setAttribute('aria-label',t('עברית','English'));
 $('#help').innerHTML=icon('help',19);
 $('#help').setAttribute('aria-label',t('Guide','מדריך'));
 $('#tools').innerHTML=(isVoice?'':ib('subtitles','subtitles',t('Transcript at current time','תמלול ברגע הנבחר'),'',pressed(S.subtitles)))+
  ib('route','path',t('Trace a connection','מציאת מסלול'),'',pressed(S.trace||S.route))+
  ib('side','side',t('Toggle reader','הצגת חלונית מידע'));
 $('#zoom').innerHTML=ib('minus','minus',t('Zoom out','התרחקות'))+btn('fit',Math.round(cam.z*100)+'%','','level',hint(t('Show the whole map','כל המפה')))+
  ib('plus','plus',t('Zoom in','התקרבות'))+ib('fit','fit',t('Fit everything','התאמה למסך'));
 $('#legend').innerHTML='<span><i class="spot" data-tone="#95c8fc"></i>'+t('Topic','נושא')+'</span><span><i class="spot squaremark" data-tone="#ffdfaa"></i>'+t('Insight','תובנה')+'</span><span>'+icon('link',14)+t('Linked evidence','קשר למקור')+'</span>';
 if(isVoice){
  $('#legend').innerHTML='<b>'+t('Outer → inner','מבחוץ פנימה')+'</b>'+[...d.voices.values(),{name:t('Overlap risk','חשד לחפיפה'),color:'#ff857e'},{name:t('Unassigned','ללא שיוך'),color:'#758397'}].map(v=>'<span>'+dot(v)+bdi(v.name)+'</span>').join('');
  $('#tools [data-act=route]').hidden=true;
 }
 $('#legend').classList.toggle('voiceLegend',isVoice);
 paintDOM($('#legend'));
}
function caption(){
 const s=S.selection;
 const levels=s?ancestors(s).filter(x=>x.type==='topic'):[];
 const roots=levels.slice(phone()?-1:-2);
 $('#crumbs').innerHTML='<div class="trail">'+btn('home',icon('compass',16)+(roots.length&&phone()?'':t('All topics','כל הנושאים')),'','',hint(t('All topics','כל הנושאים')))+roots.map(n=>icon('next',13)+btn('open',bdi(n.title),n.id)).join('')+'</div>'+
  '<div class="subline">'+num(d.count.ns)+' '+t('excerpts','קטעים')+' · '+num(d.count.nc)+' '+t('insights','תובנות')+'</div>';
 $('#guide').textContent=S.trace?(S.selection?t('Select the second node','בחרו את הצומת השני'):t('Select a starting node','בחרו צומת התחלתי')):
  S.around?t('Dashed curves show text similarity','קווים מקווקווים מציינים דמיון בין טקסטים'):S.voice?t('Voice filter active','סינון לפי קול פעיל'):'';
 if(S.mode==='voices')$('#crumbs').innerHTML='<div class="trail">'+btn('home',icon('back')+t('Map','מפה'))+t('Voice estimates','השערות קול')+'</div><div class="subline">'+t('Select a ring to read the source','בחירת טבעת תציג את המקור')+'</div>';
 if(S.voice&&!S.trace&&!S.around)$('#guide').innerHTML=btn('clearVoice',bdi(S.voice)+icon('close',14),'','',hint(t('Clear voice filter','ביטול סינון קול')));
 const peek=S.route?t('Connection path','מסלול הקשר'):s?nameOf(s,31):S.mode==='voices'?t('Voice evidence','ראיות קוליות'):S.mode==='library'?t('Wiki index','אינדקס ויקי'):t('Explore topics','בחירת נושא');
 $('#peek').innerHTML=bdi(peek)+'<small>'+num(s?s.type==='source'?s.members.length:s.hits:d.count.nt)+' '+t(s?(s.type==='source'?'links':'excerpts'):'topics',s?(s.type==='source'?'קשרים':'קטעים'):'נושאים')+' '+icon(S.drawer?'down':'up',17)+'</small>';
 $('#peek').setAttribute('aria-expanded',String(S.drawer));
}
function spark(n){
 const hist=new Uint32Array(19),q=(d.end-d.start)||1;
 for(const r of n.refs)if(r.active)hist[Math.min(18,Math.floor((r.time-d.start)/q*19))]++;
 const max=Math.max(1,...hist);
 let out='<svg class="spark" aria-hidden="true" viewBox="0 0 57 22">';
 hist.forEach((v,i)=>{const u=Math.max(1,19*Math.sqrt(v/max));out+='<rect fill="'+tone(n)+'" opacity="'+(v?.84:.16)+'" x="'+(i*3)+'" y="'+(21-u)+'" height="'+u+'" width="1.9" rx=".85"/>'});
 return out+'</svg>';
}
function topicRow(n){
 return '<button class="topic" '+nav(n)+'>'+dot(n)+'<span class="name">'+bdi(n.title)+'</span>'+spark(n)+'<span class="num">'+num(n.hits)+'</span>'+icon('next',14)+'</button>';
}
function item(n,prefix=''){
 const first=n.refs.find(x=>x.active)||n.refs[0];
 const tag=prefix||kind(n);
 return '<button class="entry" '+nav(n)+'><span class="name"><span class="tag" data-tone="'+tone(n)+'">'+dot(n,n.type==='entry'&&!n.nav?'squaremark':'')+esc(tag)+'</span><br>'+
  bdi(nameOf(n,115))+'<small>'+(first?clockLabel(first.time)+' · ':'')+
  (n.type==='source'?t('Source wording','נוסח המקור'):num(n.hits)+' '+t('excerpts','קטעים'))+'</small></span>'+icon('next',15)+'</button>';
}
function voiceInfo(r){
 let z='';
 if(r.total){
  const who=[...r.vm].map(([v,n])=>esc(v)+' × '+n).join(' · ');
  const risk=r.checks.some(v=>v[1]==='overlap');
  z='<div class="caption">'+(who?t('Voice estimates · ','שיוך משוער · ')+who:t('Unassigned voice','קול ללא שיוך'))+(risk?' · '+t('Possible overlap','חשד לחפיפה'):'')+'</div>';
 }else if(r.speaker&&r.speaker!=='unknown')z='<div class="caption">'+t('Speaker label · ','תווית דובר · ')+bdi(r.speaker)+'</div>';
 return z;
}
function quote(r,selected=false,from=null){
 const archived=from?.archive?.[r.si];
 const text=archived?archived[1]:r.title;
 const verified=!archived&&r.verified;
 const rev=archived?archived[0]:r.rev;
 const status=archived?t('Earlier transcript','תמלול קודם'):verified?t('Reviewed wording','נוסח מאושר'):t('Machine transcript','תמלול מכונה');
 const mp=r.audio?ib('listen','sound',t('Listen to original','השמעת מקור'),r.id,'data-playclip'):'';
 const pin=from?.proof?.filter(([i,v])=>i===r.si&&rev===v)||[];
 return '<figure class="'+(selected?'selected':'')+'"><figcaption>'+btn('seek',clockLabel(r.time),r.id,'clock',hint(t('Jump to time','קפיצה לזמן'))) +
  '<span class="grow">'+status+'</span>'+mp+'</figcaption><blockquote dir="auto">'+esc(text)+'</blockquote>'+
  pin.map(x=>'<div class="proof">'+t('Cited text','מובאה')+'<blockquote dir="auto">'+esc(x[2])+'</blockquote></div>').join('')+
  '<div class="tagline">'+(selected?'<span>r'+rev+' · '+(r.len/1000).toFixed(1)+'s</span>':btn('open',t('Inspect','בדיקה')+' '+icon('next',12),r.id,'act'))+
  (r.vec?btn('similar',icon('spark',14)+t('Similar','דומה'),r.id,'act'):'')+
  (!appLive&&r.anchor?'<a class="act" rel="noreferrer noopener" href="Atlas.html#e-'+Number(r.anchor)+'">'+t('Source','מקור')+' '+icon('ext',13)+'</a>':'')+
  '</div>'+(archived?'<p class="caption">'+t('A later edit exists. Open to compare.','יש עריכה חדשה יותר. פתחו להשוואה.')+'</p>':voiceInfo(r))+'</figure>';
}
function pager(rows,fn,empty=''){
 if(!rows.length)return '<p class="empty">'+(empty||t('No matches in this time window.','אין התאמות בחלון הזמן הזה.'))+'</p>';
 return rows.slice(0,S.max).map(n=>fn(n)).join('')+(rows.length>S.max?btn('more',t('Show more','הצגת עוד')+' · '+num(rows.length-S.max),'','more'):'');
}
function tabs(options){
 if(!options.length)return '';
 if(!options.some(o=>o[0]===S.tab))S.tab=options[0][0];
 return '<div class="choices">'+options.map(([k,label,n])=>btn('tab',label+(n==null?'':' <sup>'+num(n)+'</sup>'),k,'',pressed(k===S.tab))).join('')+'</div>';
}
function filterCards(list){
 const kinds=Array.from(new Set(list.map(n=>n.kind)));
 const projects=Array.from(new Set(list.map(n=>n.project).filter(Boolean)));
 const opts=[['',t('All kinds','כל הסוגים')],...kinds.map(k=>['k:'+k,t(...(labels[k]||labels.note))]),...projects.map(p=>['p:'+p,p])];
 if(!opts.some(x=>x[0]===S.filter))S.filter='';
 const rows=list.filter(n=>!S.filter||S.filter==='k:'+n.kind||S.filter==='p:'+n.project);
 return '<div class="switch"><select id="cardfilter" aria-label="'+t('Type or project','סוג או פרויקט')+'">'+
  opts.map(([v,label])=>opt(v,label,S.filter)).join('')+'</select><span class="caption">'+num(rows.length)+' '+t('results','תוצאות')+'</span></div>'+pager(rows,item);
}
function directory(subject){
 const root=!subject;
 const children=(subject?subject.kids:d.roots).filter(n=>n.active).sort((a,b)=>b.hits-a.hits);
 const list=(subject?subject.cards:d.insights).filter(n=>n.active);
 const actions=list.filter(n=>n.kind==='action');
 const rows=(subject?subject.refs:d.sources).filter(n=>n.active);
 const title=subject?'<h2 dir="auto">'+esc(subject.title)+'</h2>':'<h2 class="hero">'+(d.sources.length?esc(period(d.start,d.end)):t('Your graph','הגרף שלך'))+'</h2>';
 const sub=subject?num(rows.length)+' '+t('excerpts','קטעים')+' · '+num(list.length)+' '+t('insights','תובנות'):
  (d.sessionSet.size===1?t('One conversation','שיחה אחת'):num(d.sessionSet.size)+' '+t('recordings','הקלטות'))+' · '+elapsed(d.end-d.start);
 let top=title+'<div class="minor">'+(subject?dot(subject):icon('clock',14))+sub+'</div>';
 const opts=[];
 if(children.length)opts.push(['topics',t('Topics','נושאים'),children.length]);
 if(list.length)opts.push(['insights',t('Insights','תובנות'),list.length]);
 if(actions.length)opts.push(['actions',t('Actions','פעולות'),actions.length]);
 opts.push(['sources',t('Text','טקסט'),rows.length]);
 top+=tabs(opts);
 let body='';
 if(S.tab==='topics'){
  body='<div class="kicker">'+t('Topics by cited excerpts','נושאים לפי כמות קטעים')+'</div>'+pager(children,topicRow);
 }else if(S.tab==='insights')body=filterCards(list);
 else if(S.tab==='actions')body='<p class="disclaimer">'+t('Suggested actions require review.','הפעולות המוצעות ממתינות לבדיקה.')+'</p>'+pager(actions,item);
 else body=pager(rows,r=>quote(r));
 if(!rows.length)body+=btn('alltime',t('Show all times and voices','כל הזמנים והקולות'),'','more');
 return [top,body];
}
function evidence(n){
 const src=n.type==='source',rows=n.refs.filter(r=>r.active),other=n.related?.filter(r=>r[0].active)||[];
 const full=src||rows.length===n.refs.length;
 const top=src?'<h2 class="hero">'+clockLabel(n.time)+'</h2><div class="minor">'+stamp(n.time)+' · '+t('Excerpt','קטע')+' '+(n.anchor||n.si+1)+'</div>':
  '<h2 dir="auto">'+esc(n.headline||n.nav&&n.parent?.title||shorten(n.title,100))+'</h2>'+
  '<div class="minor">'+dot(n,'squaremark')+kind(n)+' · '+(n.status==='accepted'?t('Accepted','התקבל'):t('For review','לבדיקה'))+'</div>';
 let body='';
 if(!src&&!n.nav){
  const literal=literalQuote(n);
  if(!full)body+='<p class="disclaimer">'+t('This interpretation uses evidence outside the selected time range.','הפרשנות נשענת גם על ראיות מחוץ לחלון הזמן הנבחר.')+'</p>';
  body+='<div class="kicker">'+(literal?t('Machine transcript excerpt','מובאה מתמלול מכונה'):t('Interpretation','פרשנות'))+'</div>'+
    (literal?'<blockquote dir="auto">'+esc(n.summary)+'</blockquote>':'<p class="lead" dir="auto">'+esc(n.summary)+'</p>');
  if(n.project)body+='<div class="caption">'+t('Project','פרויקט')+' · '+bdi(n.project)+'</div>';
  if(Object.keys(n.archive).length)body+='<p class="disclaimer">'+t('Source text has changed since this entry was created.','נוסח המקור השתנה מאז יצירת הרשומה.')+'</p>';
 }
 if(src)body+=quote(n,true);
 const parents=src?[...new Set(n.members.flatMap(e=>e.parents))]:n.parents;
 body+='<div class="chips">'+parents.map(p=>btn('open',dot(p)+bdi(p.title),p.id,'chip')).join('')+btn('route',icon('path',15)+t('Trace path','מסלול'),'','chip')+'</div>';
 if(src){
  if(S.around){
   body+='<div class="kicker">'+t('Similar passages · cosine','קטעים דומים · קוסינוס')+'</div><p class="disclaimer">'+t('Text similarity suggests a connection. Check the wording before linking.','דמיון בטקסט מציע קשר אפשרי. יש לבדוק את המקור.')+'</p>'+
    S.around.map(({row,cos})=>item(row,t('Similarity','דמיון')+' '+cos.toFixed(2))).join('');
   if(!S.around.length)body+='<p class="empty">'+t('No other complete passages in range.','אין קטעים נוספים בטווח.')+'</p>';
  }
  const linked=n.members.filter(a=>!a.nav&&a.active);
  if(linked.length)body+='<div class="kicker">'+t('Cited by','מוזכר בתוך')+'</div>'+linked.map(a=>item(a)).join('');
  const context=d.sources.slice(Math.max(0,n.si-2),n.si+3).filter(r=>r.active&&r!==n&&r.session===n.session);
  if(context.length)body+='<div class="kicker">'+t('Nearby speech','הקשר סמוך')+'</div>'+context.map(r=>quote(r)).join('');
 }else{
  if(other.length)body+='<div class="kicker">'+t('Linked entries','רשומות קשורות')+'</div>'+other.map(([b,rel])=>item(b,rel==='related'?kind(b):rel)).join('');
  body+='<div class="kicker">'+t('Source excerpts','קטעי מקור')+' · '+num(rows.length)+'</div>'+pager(rows,r=>quote(r,false,n));
 }
 return [top,body];
}
function voicesView(){
 const v=d.voices.get(S.voice);
 const opts=[...d.voices.values()];
 let top='<h2>'+t('Voice evidence','ראיות קוליות')+'</h2><div class="minor">'+t('Estimates only · strict pass','השערות בלבד · סינון מחמיר')+'</div>';
 const rows=d.sources.filter(n=>n.active);
 let sum=0,risk=0,untagged=0;
 const [low,hi]=bounds();
 const map=new Map();
 for(const n of d.sources)if(n.time<=hi&&n.end>=low){
  sum+=n.total;
  for(const [who,why,c] of n.checks)if(who)map.set(who,(map.get(who)||0)+c);else if(why==='overlap')risk+=c;else untagged+=c;
 }
 const segs=opts.map((o,i)=>[o.name,map.get(o.name)||0,o.color]);
 segs.push([t('Overlap risk','סכנת חפיפה'),risk,'#ff857e'],[t('Other unassigned','ללא שיוך'),untagged,'#758397']);
 const signal=segs.slice(0,-2).reduce((s,a)=>s+a[1],0);
 let body='<p class="disclaimer">'+t('A voice label is a hypothesis. Counts are transcript units. Some words span several units.','שיוכי הקול משוערים. הספירה ביחידות תמלול. מילה אחת עשויה לכלול כמה יחידות.')+'</p>';
 if(!sum)return [top,body+'<p class="empty">'+t('No reviewed voice evidence in this window.','אין ראיות קוליות בחלון זה.')+'</p>'];
 body+='<div class="caption">'+num(signal)+' / '+num(sum)+' · '+(signal/sum*100).toFixed(1)+'% '+t('assigned','עם שיוך')+'</div><div class="railbox">'+
  segs.filter(r=>r[1]).map(([name,n,c])=>'<span data-tone="'+c+'" data-portion="'+n+'"></span>').join('')+'</div>'+
  (v?btn('voice',t('All voice estimates','כל הקולות'),'','chip'):'')+
  segs.map(([name,n,color],i)=>i<opts.length?btn('voice',dot({color})+bdi(name)+'<span class="grow"></span><bdi>'+num(n)+'</bdi>'+icon('next',15),String(i),'topic',pressed(v?.name===name)):
    '<div class="topic">'+dot({color})+name+'<span class="grow"></span><bdi>'+num(n)+'</bdi></div>').join('')+
  '<div class="kicker">'+t('Matching excerpts','קטעים מתאימים')+'</div>'+pager(rows,n=>quote(n));
 return [top,body];
}

function reader(keep=false){
 caption();
 const n=S.selection;
 const panel=$('#content'),old=panel.scrollTop;
 let [top,body]=S.route?[
   '<h2>'+t('Connection path','מסלול קשר')+'</h2><div class="minor">'+(S.route.length-1)+' '+t('stored links','קשרים שמורים')+'</div>',
   '<div class="routepath">'+S.route.map(({n,r})=>item(n)+(r?'<div class="caption">'+esc(({hierarchy:t('Subtopic','תת־נושא'),topic:t('Filed under','סיווג'),citation:t('Citation','הפניה'),related:t('Related','קשור')})[r]||r)+'</div>':'')).join('')+'</div>']:
  n&&n.type!=='topic'?evidence(n):S.mode==='voices'?voicesView():directory(n);
 const title=S.route?t('Trace','מסלול'):S.mode==='voices'?t('Voice review','סקירת קולות'):n?kind(n):S.mode==='library'?t('Wiki index','אינדקס ויקי'):t('Conversation','שיחה');
 const bar='<div class="panelnav">'+(n||S.trail.length?ib('back','back',t('Go back','חזרה')):'')+
  '<span class="eyebrow">'+esc(title)+'</span>'+(n?ib('focus','compass',t('Locate on map','איתור במפה')):'')+
  (n?ib('home','close',t('Overview','סקירה')):ib('help','help',t('How to explore','מדריך')))+'</div>';
 $('#paneltop').innerHTML=bar+top;
 panel.innerHTML=body;paintDOM($('#panel'));
 for(const node of panel.querySelectorAll('[data-portion]')){node.style.flexGrow=node.dataset.portion;node.style.background='var(--tone)'}
 panel.scrollTop=keep?old:0;
 $('#tools [data-act=route]')?.setAttribute('aria-pressed',String(!!(S.route||S.trace)));
 folio();
}
let toastTimer;
function say(text){
 const e=$('#toast');e.hidden=false;e.textContent=text;
 clearTimeout(toastTimer);toastTimer=setTimeout(()=>e.hidden=true,3650);
}
function modal(inner,body){
 const m=$('#modal');
 m.innerHTML='<div class="dialoghead">'+inner+ib('dismiss','close',t('Close','סגירה'))+'</div><div id="results">'+body+'</div>';
 if(!m.open)m.showModal();
}
function help(status=false){
 const mode=!appLive?t('This file is a private snapshot. Open the local launcher for database updates and sound.','זהו עותק פרטי. הפעילו את המשגר המקומי לקבלת עדכונים ושמע.'):
  t('The reader checks the local SQLite graph every 3 seconds while visible. It reads new records and corrections. It does not turn on a microphone.','הגרף נבדק מקומית כל 3 שניות כשהחלון גלוי. רשומות ותיקונים יופיעו אוטומטית. המיקרופון אינו מופעל.');
 modal('<h3>'+t('Inside Atlas','בתוך אטלס')+'</h3>',
 '<h4>'+t('Your private graph','הגרף הפרטי')+'</h4><p>'+mode+'</p>'+
 '<p>'+[num(d.sources.length)+' '+t('excerpts','קטעים'),num(d.topics.length)+' '+t('topic paths','נתיבי נושא'),num(d.insights.length)+' '+t('insights','תובנות'),num(d.records.length)+' '+t('entry links','קישורים בין רשומות')].join(' · ')+'</p>'+
 '<h4>'+t('Follow a thought','מעקב אחר רעיון')+'</h4><p>'+t('Select a bright circle to open a topic. Diamonds are interpretations. Zoom in for individual excerpts. Drag empty space to move, drag a topic to rearrange it. Double-click empty space to fit the graph.','עיגולים מובילים לנושאים, מעוינים לפרשנויות. התקרבו כדי להגיע לקטע. גררו רקע להזזת המפה או נושא כדי לסדר אותו. לחיצה כפולה על הרקע מאפסת את התצוגה.')+'</p>'+
 '<p>'+t('Trace a path between two nodes to see their shortest chain of recorded links in either direction. Dashed lines are suggestions based on text similarity.','בחרו שני צמתים לקבלת מסלול קצר של קשרים מתועדים בשני הכיוונים. קווים מקווקווים מציעים קטעים דומים.')+'</p>'+
 '<h4>'+t('Revisit the day','חזרה בזמן')+'</h4><p>'+t('Turn the dial, drag through the activity chart, or choose a clock time. Bar heights count excerpts by start time. Playback reveals the map as speech occurs. The current summaries can include later interpretations.','סובבו את המחוגה, גררו את פס הפעילות או בחרו שעה. גובה העמודה מציין כמה קטעים התחילו. השחזור חושף את המפה לפי זמן הדיבור. הסיכומים עשויים לכלול פרשנות מאוחרת.')+'</p>'+
 '<p>'+t('Times follow the recorded media. Automatic text and voice labels can be wrong. Listening decodes at most 22 seconds from the matched local audio file.','השעות מבוססות על ההקלטה. ייתכנו טעויות בזיהוי המילים והקולות. ההאזנה מפענחת עד 22 שניות מקובץ המקור.')+'</p>'+
 '<p><kbd>⌘ K</kbd> '+t('Search','חיפוש')+' · <kbd>Space</kbd> '+t('Play','ניגון')+' · <kbd>0</kbd> '+t('Fit','התאמה')+' · <kbd>Esc</kbd> '+t('Back','חזרה')+'</p>');
}
let options=[],choice=0;
function search(){
 modal(icon('find',20)+'<input id="query" dir="auto" autocomplete="off" maxlength="180" placeholder="'+t('Search every topic and spoken line','חיפוש בכל הנושאים והתמלול')+'" aria-label="'+t('Search','חיפוש')+'">','');
 const input=$('#query');
 input.addEventListener('input',matches);matches();input.focus();
}
function matches(){
 const q=fold($('#query').value);
 const words=q.split(' ').filter(Boolean);
 const pool=q?[...d.topics,...d.insights,...d.sources]:[...d.groups,...d.insights.filter(n=>n.kind==='action')];
 const result=[];
 for(const n of pool){
  if(S.trace&&(!n.active||n===S.selection))continue;
  const hay=n.keywords??=fold([n.title,n.summary,n.project,n.type==='source'?when(n.time)+' #'+n.anchor:null].filter(Boolean).join(' '));
  if(!words.every(w=>hay.includes(w)))continue;
  const priority=(q&&fold(n.title)===q?80:0)+(n.type==='topic'?12:n.type==='entry'?6:0)+(n.active?2:0)+(q&&hay.startsWith(q)?3:0);
  result.push([n,priority]);
 }
 result.sort((a,b)=>b[1]-a[1]);
 options=result.slice(0,60).map(([n])=>n);choice=0;
 const label=q?num(result.length)+' '+t('matches','התאמות'):t('Browse the index','עיון באינדקס');
 $('#results').innerHTML='<div class="kicker">'+label+'</div>'+options.map((n,i)=>{
  const meta=n.type==='source'?clockLabel(n.time):bdi(shorten(pathName(n),41));
  return '<button class="sresult '+(i?'':'active')+'" '+nav(n)+'>'+dot(n)+'<span class="name"><span class="tag">'+kind(n)+' · '+meta+(n.active?'':' · '+t('outside range','מחוץ לטווח'))+'</span><br>'+bdi(nameOf(n,94))+'</span>'+icon('next')+'</button>';
 }).join('');
 paintDOM($('#results'));
 $('#results').scrollTop=0;
}
function queryKey(e){
 if(e.key==='Enter'&&options[choice]){e.preventDefault();openNode(options[choice]);return}
 if(!['ArrowDown','ArrowUp'].includes(e.key)||!options.length)return;
 e.preventDefault();choice=(choice+(e.key==='ArrowDown'?1:-1)+options.length)%options.length;
 for(const [i,row] of Array.from(document.querySelectorAll('.sresult')).entries()){
  row.classList.toggle('active',i===choice);if(i===choice)row.scrollIntoView({block:'nearest'});
 }
}
let playingAudio=null,clipURL='',clipJob=0;
function stopAudio(){
 clipJob++;
 if(playingAudio)playingAudio.pause();
 playingAudio=null;
 if(clipURL)URL.revokeObjectURL(clipURL);
 clipURL='';$('#player').replaceChildren();$('#player').hidden=true;
}
async function listen(n){
 if(!n?.audio||!appLive||!online)return say(t('Connect the local audio reader.','יש להפעיל את הנגן המקומי.'));
 pause();stopAudio();
 const job=clipJob,box=$('#player');
 box.hidden=false;box.innerHTML=icon('sound')+t('Verifying recording…','אימות הקלטה…')+ib('stopAudio','close',t('Stop','עצירה'));
 try{
  const res=await fetch('clip',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({uid:n.id,revision:n.rev,tag:liveTag})});
  if(!res.ok||res.headers.get('Content-Type')!=='audio/wav')throw Error();
  const data=await res.blob();
  if(job!==clipJob)return;
  if(data.size<44||data.size>22*32000+1024)throw Error();
  clipURL=URL.createObjectURL(data);
  const el=playingAudio=new Audio(clipURL);el.controls=true;
  box.innerHTML=clockLabel(n.time)+ib('stopAudio','close',t('Stop','עצירה'));
  box.insertBefore(el,box.lastElementChild);
  try{await el.play()}catch{}
 }catch{if(job===clipJob){stopAudio();say(t('Could not verify or load this clip.','הקטע לא אומת או לא זמין.'))}}
}
