'use strict';
(()=>{
  const $=id=>document.getElementById(id);
  const doc=JSON.parse($('drafts').textContent);
  $('drafts').remove();
  let en=false, view='all', q='', index=0, hits=[];
  const t=(he,english)=>en?english:he;
  const text=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const pad=x=>String(x).padStart(2,'0');
  const clock=v=>'<bdi>'+[Math.floor(v/3600000),Math.floor(v/60000)%60,Math.floor(v/1000)%60].map(pad).join(':')+'</bdi>';
  const names=()=>({all:t('כל ההקלטה','All windows'),numbers:t('מספרים','Numbers'),
    negation:t('מילות שלילה','Negations'),gap:t('גרסה חסרה','Missing pass'),
    overlap:t('חפיפה','Overlap'),changed:t('ניסוח שונה','Different wording')});
  const risk=r=>['numbers','negation','gap','overlap'].filter(k=>r[k]);
  const flags=r=>risk(r).map(k=>'<span class="flag '+k+'">'+names()[k]+'</span>').join(' ');
  const segments=r=>r.layers.flat();
  const matches=(r,v)=>v==='all'||(v==='changed'?r.difference>=.4:r[v]);
  const finder=r=>!q||segments(r).some(s=>s.t.toLowerCase().includes(q));
  function header(){
    document.documentElement.lang=en?'en':'he';
    document.documentElement.dir=en?'ltr':'rtl';
    $('header').innerHTML='<div class="mark"><i></i> ATLAS <span>/</span> '+t('חדר האזנה','Listening room')+'</div>'+
      '<div class="buttons"><a href="'+text(doc.atlas)+'">'+t('חזרה לאטלס','Open Atlas')+'</a>'+
      '<button data-action="language">'+(en?'עברית':'English')+'</button></div>';
    $('controls').innerHTML='<div class="intro"><div><h1>'+t('מה נאמר כאן?','What was said?')+'</h1><p>'+
      t('אותו אודיו, כמה תמלולים. כל גרסה מוצגת כפי שנשמרה.','One recording, multiple passes. Each version is shown as recorded.')+
      '</p></div><input id="find" type="search" aria-label="'+t('חיפוש בתמלולים','Search transcripts')+
      '" placeholder="'+t('חיפוש בכל הגרסאות…','Search all passes…')+'"></div><div class="filters" id="filters"></div>';
    $('find').value=q;
    $('find').oninput=e=>{q=e.target.value.trim().toLowerCase();apply(0)};
  }
  function apply(pos){
    hits=[];
    const keys=Object.keys(names());
    const counts=Object.fromEntries(keys.map(k=>[k,0]));
    for(const r of doc.buckets){
      if(!finder(r))continue;
      for(const k of keys)if(matches(r,k))counts[k]++;
      if(matches(r,view))hits.push(r);
    }
    $('filters').innerHTML=keys.map(k=>'<button data-filter="'+k+'" aria-pressed="'+(k===view)+'">'+names()[k]+
      ' <bdi>'+counts[k]+'</bdi></button>').join('');
    select(pos);
  }
  const marked=(v,other)=>{
    const parts=v.split(/([\p{L}\p{M}\p{N}]+)/gu);
    return parts.map((s,i)=>i%2&&other.length&&other.some(set=>!set.has(s.toLowerCase()))?
      '<mark>'+text(s)+'</mark>':text(s)).join('');
  };
  function lines(r,pass,sets){
    const other=sets.filter((set,i)=>i!==pass&&set.size);
    return r.layers[pass].map(s=>{
      const when=clock(s.a);
      let label=when;
      if(s.id)label='<a target="_blank" rel="noopener noreferrer" href="'+text(doc.atlas)+'#e-'+s.id+'">'+when+' ↗</a>'+
        '<span class="voice">'+(s.speaker==='unknown'?t('ללא שיוך','Unassigned'):text(s.speaker))+'</span>';
      if(s.verified)label+=' <span>'+t('סומן כמבוקר במקור','Marked reviewed at source')+'</span>';
      return '<div class="entry"><div class="line">'+label+'</div><p dir="auto">'+marked(s.t,other)+'</p></div>';
    }).join('')||'<p class="quiet">'+t('אין קטע שמרכזו בחלון הזה','No segment centered in this window')+'</p>';
  }
  function select(pos){
    index=Math.min(Math.max(0,pos),Math.max(0,hits.length-1));
    const r=hits[index];
    if(!r){
      $('queue').innerHTML='';
      $('sheets').innerHTML='<h2>'+t('אין חלונות מתאימים','No matches')+'</h2>';
      return;
    }
    let lo=Math.max(0,Math.min(index-4,hits.length-10));
    $('queue').innerHTML='<div class="total">'+t('רצף ההקלטה','Recording timeline')+' <bdi>'+(index+1)+' / '+hits.length+
      '</bdi></div><input id="slider" type="range" min="0" max="'+(hits.length-1)+'" value="'+index+'" aria-label="'+
      t('בחירת חלון','Choose window')+'"><div class="rail">'+hits.slice(lo,lo+10).map((x,j)=>
      '<button data-jump="'+(lo+j)+'" aria-current="'+(index===lo+j)+'">'+clock(x.at)+
      '<span class="meter"><progress max="1" value="'+x.difference+'"></progress></span>'+
      '<span class="n">'+risk(x).length+'</span></button>').join('')+'</div>';
    $('slider').onchange=e=>{select(Number(e.target.value));$('slider').focus()};
    const sets=r.layers.map(layer=>new Set(layer.flatMap(s=>s.t.toLowerCase().match(/[\p{L}\p{M}\p{N}]+/gu)||[])));
    const names=[t('הגרסה באטלס','Atlas transcript'),...doc.models];
    $('sheets').innerHTML='<div class="row"><div aria-live="polite"><h2>'+clock(r.at)+' – '+clock(r.at+doc.width)+
      '</h2><div class="badges">'+flags(r)+'</div></div><div class="buttons">'+
      '<button data-action="prev" '+(index===0?'disabled':'')+'>'+t('הקודם','Previous')+'</button>'+
      '<button data-action="next" '+(index===hits.length-1?'disabled':'')+'>'+t('הבא','Next')+'</button></div></div>'+
      '<p class="note">'+t('החלוקה לפי אמצע כל קטע. גבולות שונים עשויים להזיז מילים לחלון הסמוך. הסימון מצביע על הבדלים בין טיוטות, גם כשההבדל הוא באופן הכתיבה.',
      'Segments are grouped by midpoint. Timing shifts can move words to a neighboring window. Highlights show differences including spelling.')+'</p>'+
      '<div class="versions">'+names.map((name,i)=>'<article><div class="cap"><small>'+t('תמלול מכונה','Machine transcript')+
      ' · '+pad(i+1)+'</small><h3 dir="auto">'+text(name)+'</h3></div>'+lines(r,i,sets)+'</article>').join('')+'</div>'+
      '<footer>'+t('פתחו חותמת זמן כדי לבדוק את מקור הקטע באטלס. הסכמה בין טיוטות אינה אימות אנושי.',
      'Time links open the source in Atlas. Agreement across passes is not human verification.')+'</footer>';
    if(!q&&view==='all'){try{history.replaceState(null,'','#w-'+(index+1))}catch{}}
  }
  document.addEventListener('click',e=>{
    const b=e.target.closest('button');
    if(!b)return;
    if(b.dataset.filter){view=b.dataset.filter;apply(0);return}
    if(b.dataset.jump!=null){select(Number(b.dataset.jump));return}
    const a=b.dataset.action;
    if(a==='language'){en=!en;header();apply(index)}
    if(a==='prev'||a==='next'){
      select(index+(a==='prev'?-1:1));
      document.querySelector('[data-action="'+a+'"]')?.focus({preventScroll:true});
    }
  });
  document.addEventListener('keydown',e=>{
    if(e.target.closest('input')||e.altKey||e.metaKey||e.ctrlKey)return;
    if(e.key==='j'||e.key==='k'){select(index+(e.key==='j'?1:-1));e.preventDefault()}
  });
  const start=/^#w-(\d{1,5})$/.exec(location.hash);
  header();apply(start?Number(start[1])-1:0);
})();
