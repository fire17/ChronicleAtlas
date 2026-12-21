'use strict';
(()=>{
const $=s=>document.querySelector(s);
const {pages,zone,atlas}=JSON.parse($('#connections').textContent);
$('#connections').remove();
const html=x=>String(x).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])).replace(/\r/g,'&#13;');
const fold=x=>x.normalize('NFKD').toLowerCase().replace(/\p{M}/gu,'').replace(/\s+/g,' ').trim();
const where=new Map();
const clock=new Intl.DateTimeFormat('en-GB',{timeZone:zone,hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
const day=new Intl.DateTimeFormat('en-GB',{timeZone:zone,day:'2-digit',month:'2-digit',year:'numeric'});
const time=a=>'<bdi>'+clock.format(a)+'</bdi>';
const date=a=>'<bdi>'+day.format(a)+'</bdi>';
const count=n=>n.toLocaleString('en');
const base=pages[0].a,stop=pages.reduce((m,r)=>Math.max(m,r.b),base+1);
const anchors=pages.map((p,i)=>{
  p.vec=Int8Array.from(atob(p.v),x=>x.charCodeAt(0));
  delete p.v;
  p.len=Math.sqrt(p.vec.reduce((s,v)=>s+v*v,0));
  p.terms=p.rows.map(r=>fold(r.t));
  p.rows.forEach(r=>where.set(r.id,i));
  return i;
});
const days=[...new Set(pages.map(p=>day.format(p.a)))];
let en=false,gap=120000,filter='',search='',matches=anchors,seen=6,current=0,order='score',picked=0;
const t=(he,eng)=>en?eng:he;
const button=(act,label,extra='',value=0)=>'<button type="button" data-do="'+act+'" data-id="'+value+'" '+extra+'>'+label+'</button>';
const link=(r,label)=>'<a href="'+html(atlas)+'#e-'+r.id+'" target="_blank" rel="noopener noreferrer">'+label+' ↗</a>';
const option=(id,text,v)=>'<option value="'+html(id)+'"'+(id===v?' selected':'')+'>'+html(text)+'</option>';
const brand='<svg width="46" height="38" viewBox="0 0 46 38" fill="none" aria-hidden="true">'+
  '<g stroke="currentColor" stroke-width="2"><path d="M4 31a19 19 0 0 1 38 0M4 31a12 12 0 0 1 24 0M4 31a6 6 0 0 1 12 0"/></g>'+
  '<circle cx="4" cy="31" r="3" fill="#e2ba75"/><circle cx="28" cy="31" r="3" fill="#9de0ca"/></svg>';
function find(){
  const match=location.hash.match(/^#e-(\d+)$/);
  picked=match?Number(match[1]):0;
  current=where.get(picked)??0;
}
function similarity(a,b){
  let sum=0;
  for(let i=0;i<a.vec.length;i++)sum+=a.vec[i]*b.vec[i];
  return sum/(a.len*b.len);
}
function rank(){
  const a=pages[current],list=[];
  for(const i of anchors){
    const b=pages[i];
    if(current===i||filter&&day.format(b.a)!==filter)continue;
    if(a.s===b.s&&a.b+gap>b.a&&b.b+gap>a.a)continue;
    list.push({i,cos:similarity(a,b)});
  }
  list.sort((a,b)=>b.cos-a.cos||a.i-b.i);
  const best=list.slice(0,24).map((r,i)=>({...r,rank:i+1}));
  return order==='score'?best:best.sort((a,b)=>a.i-b.i);
}
function header(){
  document.documentElement.dir=en?'ltr':'rtl';
  document.documentElement.lang=en?'en':'he';
  document.title=t('אטלס · קטעים קשורים','Atlas · Related passages');
  $('#mast').innerHTML='<strong dir="ltr">'+brand+' Atlas</strong><span>'+t('עותק פרטי','Private copy')+'</span>'+
    '<a href="'+html(atlas)+'">'+t('לתמלול','Transcript')+' ↗</a>'+button('lang',t('English','עברית'));
  $('#intro').innerHTML='<div><h1>'+t('מתי עוד דיברנו על זה?','When else did this come up?')+'</h1>'+
    '<p>'+t('חפשו מילה או שעה ובחרו קטע כדי לראות היכן עלו נושאים דומים.',
             'Find a word or time, then follow a passage to similar moments.')+'</p></div>'+
    '<div id="coverage"><bdi>'+count(pages.length)+'</bdi>'+t('קטעים','passages')+' · <bdi>'+count(where.size)+'</bdi>'+t('שורות','lines')+'</div>';
  $('footer').innerHTML='<span>'+t('דירוג לפי דמיון בין טקסטים. גם קטעים שסותרים זה את זה עשויים להופיע יחד.',
    'Text similarity can surface contradictory statements. Check the original recording.')+'</span><bdi>'+html(zone)+'</bdi>';
}
function controls(){
  $('#panel').innerHTML='<div id="finder"><input id="query" type="search" maxlength="160" dir="auto" autocomplete="off" placeholder="'+
    t('מילים, שעה או מספר שורה','Words, time or line number')+'" aria-label="'+t('חיפוש בתמלול','Find in transcript')+'">'+
    '<small id="hit" role="status"></small>'+button('prev',t('הקודם','Previous'))+button('next',t('הבא','Next'))+'</div>'+
    '<div id="chart" dir="ltr"></div><label id="range"><span>'+t('תנועה בזמן','Move in time')+'</span>'+
    '<input id="slider" dir="ltr" type="range" min="0" max="'+(pages.length-1)+'" value="'+current+'"></label>';
  $('#query').value=search;
}
function mark(){
  const i=matches.indexOf(current);
  $('#hit').innerHTML=matches.length?'<bdi>'+(i<0?'–':count(i+1))+' / '+count(matches.length)+'</bdi>':t('אין תוצאות','No match');
  for(const id of ['prev','next'])$('[data-do='+id+']').disabled=!matches.length;
  $('#slider').value=current;
  $('#slider').setAttribute('aria-valuetext',day.format(pages[current].a)+' '+clock.format(pages[current].a));
}
function chart(list){
  const x=i=>16+968*(pages[i].a-base)/(stop-base),start=x(current);
  const bin=new Uint16Array(160);
  for(const p of pages)bin[Math.min(159,Math.floor(160*(p.a-base)/(stop-base)))]++;
  const peak=Math.max(...bin);
  let parts='<svg viewBox="0 0 1000 145" role="img" aria-label="'+
    t('הקשתות מחברות את הקטע הנבחר לקטעים דומים לפי הזמן','Arcs join the selected passage to nearby meanings along the timeline')+'">';
  for(let i=0;i<160;i++){
    if(bin[i])parts+='<path class="tick" d="M'+(18+i*6.05)+' 110v'+(5+24*bin[i]/peak)+'"/>';
  }
  for(const {i,rank} of [...list].reverse()){
    const end=x(i),height=22+74*Math.sqrt(Math.abs(start-end)/968);
    parts+='<path class="arc a'+rank+'" d="M'+start+' 108 Q'+(start+end)/2+' '+(108-2*height)+' '+end+' 108"/>'+
      '<circle class="mark" cx="'+end+'" cy="108" r="4.5"/>';
  }
  parts+='<path class="now" d="M'+start+' 24V143"/><circle class="pin" cx="'+start+'" cy="108" r="7"/></svg>';
  $('#chart').innerHTML=parts+'<div id="scale">'+time(base)+'<strong>'+date(pages[current].a)+' · '+time(pages[current].a)+'</strong>'+time(stop)+'</div>';
}
function lines(p){
  return p.rows.map(r=>'<figure'+(r.id===picked?' class="picked"':'')+'><figcaption>'+
      link(r,time(r.a))+'<span>'+(r.checked?t('נוסח מאושר','Reviewed wording'):t('תמלול לא מאומת','Unverified transcript'))+'</span></figcaption>'+
      '<blockquote dir="auto">'+html(r.t)+'</blockquote></figure>').join('');
}
function update(){
  const p=pages[current];
  const hits=rank();
  mark();
  chart(hits.slice(0,6));
  $('#seed').innerHTML='<div class="head"><h2>'+t('הקטע שנבחר','Selected passage')+'</h2>'+link(p.rows[0],t('מקור','Source'))+'</div>'+
    '<div class="period">'+date(p.a)+'<bdi>'+clock.format(p.a)+' – '+clock.format(p.b)+'</bdi></div>'+
    '<div class="lines">'+lines(p)+'</div>';
  $('#related').innerHTML='<div class="head"><h2>'+t('קשרים אפשריים','Possible links')+'</h2>'+
    button('order',order==='score'?t('לפי דמיון','By similarity'):t('לפי זמן','By time'))+'</div>'+
    '<div class="filters"><label>'+t('מרחק','Gap')+' <select id="gap">'+
    [[0,t('כל מרחק','Any')],[120000,t('2 דקות לפחות','At least 2 min')],[1800000,t('חצי שעה לפחות','At least 30 min')],[3600000,t('שעה לפחות','At least 1 hour')]]
      .map(([v,desc])=>option(v,desc,gap)).join('')+'</select></label><label>'+t('יום','Day')+' <select id="day">'+
    option('',t('כל הימים','All days'),filter)+days.map(d=>option(d,d,filter)).join('')+'</select></label></div>'+
    '<p class="note">'+t('עד 24 הצעות לפי דמיון בתוכן. הציון אינו מדד לאמינות.','Up to 24 suggestions by meaning. The score does not measure accuracy.')+'</p>'+
    (hits.length?hits.slice(0,seen).map(({i,rank,cos})=>{
      const b=pages[i];
      return '<article><div class="rank"><bdi>'+String(rank).padStart(2,'0')+'</bdi><strong>'+time(b.a)+'</strong>'+
        date(b.a)+'<span>'+t('דמיון','Cosine')+' <bdi>'+cos.toFixed(2)+'</bdi></span></div>'+
        '<details><summary>'+t('תמלול','Transcript')+' · '+b.rows.length+' '+t('שורות','lines')+'</summary>'+
        '<div class="lines">'+lines(b)+'</div></details>'+
        '<blockquote dir="auto">'+html(b.rows.find(r=>r.t.trim())?.t||'')+'</blockquote>'+
        '<div class="actions">'+button('follow',t('מעבר לקטע','Follow passage'),'',i)+link(b.rows[0],t('מקור','Source'))+'</div></article>';
    }).join('')+(hits.length>seen?button('more',t('עוד קטעים','More passages')):''):
      '<p class="empty">'+t('אין קטעים בטווח שנבחר. אפשר לצמצם את המרחק או לבחור יום אחר.','No passages in range. Try another day or a smaller gap.')+'</p>');
}
function choose(i,replace=false){
  if(!Number.isInteger(i)||!pages[i])return;
  current=i;
  picked=pages[i].rows[0].id;
  const q=fold(search);
  const which=pages[i].rows.find((r,k)=>q&&(pages[i].terms[k].includes(q)||q==='#'+r.id||clock.format(r.a).startsWith(q)));
  if(which)picked=which.id;
  const hash='#e-'+picked;
  if(location.hash!==hash){
    try{history[replace?'replaceState':'pushState'](null,'',hash)}
    catch{location.hash=hash}
  }
  seen=6;
  update();
}
function move(step){
  if(!matches.length)return;
  const at=matches.indexOf(current);
  choose(matches[at<0?(step>0?0:matches.length-1):(at+step+matches.length)%matches.length]);
}
document.addEventListener('click',e=>{
  const b=e.target.closest('button[data-do]');
  if(!b)return;
  switch(b.dataset.do){
    case 'lang':en=!en;header();controls();update();break;
    case 'next':move(1);break;
    case 'prev':move(-1);break;
    case 'follow':choose(+b.dataset.id);$('#panel').scrollIntoView({block:'start'});break;
    case 'order':order=order==='score'?'time':'score';update();$('[data-do=order]').focus({preventScroll:true});break;
    case 'more':seen+=6;update();break;
  }
});
document.addEventListener('input',e=>{
  if(e.target.id==='query'){
    search=e.target.value;
    const term=fold(search);
    matches=!term?anchors:anchors.filter(i=>pages[i].terms.some(v=>v.includes(term))||pages[i].rows.some(r=>
      term==='#'+r.id||clock.format(r.a).startsWith(term)));
    if(term&&matches.length)choose(matches[0],true);
    else mark();
  }
  if(e.target.id==='slider')choose(+e.target.value,true);
});
document.addEventListener('change',e=>{
  if(e.target.id==='gap')gap=+e.target.value;
  else if(e.target.id==='day')filter=e.target.value;
  else return;
  seen=6;update();$('#'+e.target.id).focus({preventScroll:true});
});
document.addEventListener('keydown',e=>{
  if(e.key==='Enter'&&e.target.id==='query'){e.preventDefault();move(e.shiftKey?-1:1)}
});
addEventListener('hashchange',()=>{find();seen=6;update()});
find();header();controls();update();
})();
