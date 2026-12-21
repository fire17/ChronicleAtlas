'use strict';
(()=>{
  const $=s=>document.querySelector(s);
  const root=$('#source'), data=JSON.parse(root.textContent);
  root.remove();
  const esc=v=>String(v).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const fmt=new Intl.NumberFormat('en-US');
  const count=x=>'<bdi>'+fmt.format(x)+'</bdi>';
  let english=false;
  const t=(a,b)=>english?b:a;
  const checks=()=>[t('תמיכה נוספת','Corroborated'),t('הצעה חדשה','New suggestion'),t('חשד לחפיפה','Possible overlap'),
    t('מחלוקת','Conflict'),t('חילוף דוברים','Turn boundary'),t('תמיכה חלשה','Weak signal'),t('תזמון לא ודאי','Timing uncertain')];
  const words=[], byRow=[], totals=Array(7).fill(0), lanes=Array.from({length:data.voices.length+2},()=>[]);
  let end=0;
  for(const [row,[offset,part,line]] of data.rows.entries()){
    const indices=[];
    for(const [value,left,right,old,now,code,agree,risk,bins,other] of line){
      const start=left??offset;
      end=Math.max(end,right??start+1);
      indices.push(words.length);
      const lane=now>=0?now:data.voices.length+(now===-2?0:1);
      lanes[lane].push(words.length);
      words.push({row,ordinal:indices.length-1,value,start,left,right,old,now,code,agree,risk,bins,other,lane,part});
      totals[code]++;
    }
    byRow.push(indices);
  }
  const color=i=>['#247967','#3d639e','#a46923','#714989','#926137','#457b87'][i%6];
  const laneColor=i=>i===data.voices.length?'#c6654a':i===data.voices.length+1?'#918c81':color(i);
  const laneName=i=>data.voices[i]??(i===data.voices.length?checks()[2]:t('ללא שיוך','Unassigned'));
  const voice=i=>i===-2?checks()[2]:i<0?t('ללא שיוך','Unassigned'):esc(data.voices[i]);
  const clock=(ms,fine=false)=>{
    const v=Math.max(0,ms);
    return '<bdi>'+[Math.floor(v/36e5),Math.floor(v/6e4)%60,Math.floor(v/1e3)%60].map(n=>String(n).padStart(2,'0')).join(':')+
        (fine?'.'+String(v%1000).padStart(3,'0'):'')+'</bdi>';
  };
  let filter=-1,track=-1,term='',hits=[],cursor=0,span=0,anchor=0;
  const init=/^#word-(\d{1,6})$/.exec(location.hash);
  function frame(){
    document.documentElement.lang=english?'en':'he';
    document.documentElement.dir=english?'ltr':'rtl';
    $('header').innerHTML='<a href="'+data.atlas+'"><b>ATLAS</b> · '+t('חזרה להקלטה','Open recording')+
      '</a><button id="language">'+(english?'עברית':'English')+'</button>';
    const name=data.local_confirmation?t('מפת קולות בסינון מחמיר','Voice map · Strict review'):t('מפת הקולות','Voice map');
    document.title='Atlas · '+name;
    $('#explore').innerHTML='<div class="hero"><div><h1>'+name+'</h1><p>'+
      (data.local_confirmation?t('מוצגים שיוכים שנתמכו גם בבדיקת קול מקומית של הקטע. השמות משוערים. ',
        'Proposed labels also require voice evidence inside the excerpt. Names remain provisional. '):'')+
      t('השערות לפי מילה. בחרו שורה או נקודה במפה כדי לבדוק את הייחוס.','Word-level hypotheses. Pick a lane or a point in time to inspect an attribution.')+
      '</p></div><div class="stamp">'+clock(end)+'<small>'+count(words.length)+' '+t('יחידות תמלול','transcript tokens')+
      '</small></div></div><div class="zoom"><b>'+t('זמן מתחילת ההקלטה','Recording time')+'</b><div>'+
      [[0,t('הכול','All')],[3600000,t('שעה','Hour')],[300000,t('5 דקות','5 min')],[60000,t('דקה','Minute')]].map(([s,l])=>
      '<button data-span="'+s+'">'+l+'</button>').join('')+'</div></div>'+
      '<div id="map"></div><div class="control"><select id="filter" aria-label="'+t('סיבת בדיקה','Review reason')+'">'+
      [t('כל המצבים','All reasons'),...checks()].map((s,i)=>'<option value="'+(i-1)+'">'+s+(i?' · '+fmt.format(totals[i-1]):'')+'</option>').join('')+
      '</select><select id="track" aria-label="'+t('קול','Voice')+'"><option value="-1">'+t('כל הקולות','All voices')+'</option>'+
      lanes.map((_,i)=>'<option value="'+i+'">'+esc(laneName(i))+'</option>').join('')+'</select>'+
      '<input id="find" dir="auto" type="search" maxlength="100" aria-label="'+t('חיפוש בתמלול','Search transcript')+'" placeholder="'+t('חיפוש בתמלול','Search transcript')+'">'+
      '<button id="reset">'+t('איפוס','Reset')+'</button></div><div id="nav"></div>';
    $('#filter').value=String(filter);
    $('#track').value=String(track);
    $('#find').value=term;
    $('#find').oninput=e=>{term=e.target.value;refresh(0)};
    $('#filter').onchange=e=>{filter=Number(e.target.value);refresh(0)};
    $('#track').onchange=e=>{track=Number(e.target.value);refresh(0)};
    $('footer').textContent=t('כל המילים הן תמלול מכונה. שם משוער יכול להיות שגוי. צבע או הסכמה בין מודלים אינם אימות. כמות המילים אינה משך הדיבור או מספר האנשים בחדר.',
      'Machine transcript. Proposed names can be wrong. Model agreement is unverified. Token counts do not measure speaking time or room occupancy.');
  }
  function refresh(target){
    const query=term.trim().toLowerCase();
    hits=[];
    for(const [row,indices] of byRow.entries()){
      if(query&&!data.rows[row][2].map(v=>v[0]).join('').toLowerCase().includes(query))continue;
      for(const id of indices){
        const w=words[id];
        if((filter===-1||filter===w.code)&&(track===-1||track===w.lane))hits.push(id);
      }
    }
    const i=hits.indexOf(target);
    show(i<0?0:i);
  }
  function draw(current){
    const duration=Math.max(1,span?Math.min(end,span):end);
    anchor=Math.max(0,Math.min(end-duration,(current?.start||0)-duration/2));
    for(const b of document.querySelectorAll('[data-span]'))b.setAttribute('aria-pressed',String(Number(b.dataset.span)===span));
    const map=$('#map');
    if(!map.hasChildNodes()){
      map.innerHTML=lanes.map((lane,i)=>'<div class="lane"><button data-lane="'+i+'"><span>'+esc(laneName(i))+'</span><small>'+count(lane.length)+'</small></button>'+
        '<canvas width="1440" height="46" aria-hidden="true" data-bar="'+i+'"></canvas></div>').join('')+
        '<div class="axis" dir="ltr"></div>';
    }
    for(const [i,lane] of lanes.entries()){
      $('[data-lane="'+i+'"]').setAttribute('aria-pressed',String(i===track));
      const canvas=$('[data-bar="'+i+'"]'),ctx=canvas.getContext('2d'),bins=new Uint32Array(360);
      for(const key of lane){
        const t=words[key].start;
        if(t>=anchor&&t<anchor+duration)bins[Math.floor((t-anchor)*360/duration)]++;
      }
      ctx.clearRect(0,0,1440,46);
      ctx.fillStyle=laneColor(i);
      const max=Math.max(1,...bins);
      bins.forEach((n,i)=>{if(n>0){
        const h=Math.max(6,Math.ceil(42*Math.sqrt(n/max)));
        ctx.fillRect(i*4,23-h/2,3.5,h);
      }});
      if(current){
        ctx.fillStyle='#112523';
        ctx.fillRect(Math.min(1436,(current.start-anchor)*1440/duration),0,4,46);
      }
    }
    $('.axis').innerHTML=clock(anchor)+clock(anchor+duration);
  }
  let clipAbort=null,clipUrl=null;
  function stop(){
    clipAbort?.abort();
    clipAbort=null;
    const player=$('#playback audio');
    if(player){player.pause();player.removeAttribute('src');player.load()}
    if(clipUrl){URL.revokeObjectURL(clipUrl);clipUrl=null}
    $('#playback')?.replaceChildren();
  }
  window.addEventListener('pagehide',stop);
  async function listen(word){
    const w=words[hits[cursor]],slot=$('#playback');
    if(!slot||!w)return;
    stop();
    const request=new AbortController();
    clipAbort=request;
    slot.textContent=t('טוען מהקובץ המקורי…','Reading original file…');
    try{
      const blob=await window.AtlasClip(w.row+1,word?w.ordinal:undefined,request.signal);
      if(request.signal.aborted)return;
      clipUrl=URL.createObjectURL(blob);
      const a=document.createElement('audio');
      a.controls=true;
      a.src=clipUrl;
      a.setAttribute('aria-label',t('השמעת הקטע','Playback'));
      slot.replaceChildren(a);
      a.play().catch(()=>{});
    }catch{
      if(!request.signal.aborted)slot.textContent=t('הקובץ חסר או שאינו תואם למקור.','Missing or mismatched audio source.');
    }
  }
  function tools(w){
    if(!data.clips||typeof window.AtlasClip!=='function')return '';
    const valid=data.clips[String(w.row+1)];
    if(!valid)return '';
    return '<div class="listen">'+(valid.includes(w.ordinal)?'<button id="single">'+t('השמעת מילה','Play word')+'</button>':'')+
      '<button id="excerpt">'+t('השמעת קטע','Play excerpt')+'</button></div><div id="playback" role="status"></div>';
  }
  function show(pos){
    stop();
    cursor=Math.max(0,Math.min(hits.length-1,pos));
    const id=hits[cursor],w=words[id];
    draw(w);
    const nav=$('#nav'),context=$('#context'),details=$('#details');
    if(w==null){
      nav.textContent=t('לא נמצאו מילים במסננים האלה.','No words match these filters.');
      context.replaceChildren();details.replaceChildren();return;
    }
    nav.innerHTML='<button id="prev" '+(cursor?'':'disabled')+'>'+t('הקודמת','Previous')+'</button>'+
      '<bdi>'+count(cursor+1)+' / '+count(hits.length)+'</bdi><input id="scrub" type="range" min="0" max="'+(hits.length-1)+
      '" value="'+cursor+'" aria-label="'+t('דילוג בין התוצאות','Browse matches')+'"><button id="next" '+(cursor+1<hits.length?'':'disabled')+'>'+t('הבאה','Next')+'</button>';
    $('#scrub').onchange=e=>{show(Number(e.target.value));$('#scrub').focus({preventScroll:true})};
    const r=w.row, names=checks();
    let body='<h2>'+t('במילים שנקלטו','Captured words')+'</h2>';
    for(let j=Math.max(0,r-1);j<=Math.min(data.rows.length-1,r+1);j++){
      body+='<article'+(j===r?' class="here"':'')+'><a href="'+data.atlas+'#e-'+(j+1)+'">'+clock(data.rows[j][0])+' · '+
        t('תמלול מכונה','Machine transcript')+' ↗</a><p dir="auto">'+byRow[j].map(k=>{
          const x=words[k];
          return '<button class="token c'+x.code+'" data-word="'+k+'" aria-current="'+(k===id)+'" title="'+esc(names[x.code])+'">'+esc(x.value)+'</button>';
        }).join('')+'</p></article>';
    }
    context.innerHTML=body;
    const detail=(k,v)=>'<div><dt>'+k+'</dt><dd>'+v+'</dd></div>';
    const check=names[w.code],ms=v=>count(v*10)+' ms';
    details.innerHTML='<small>'+t('פרטי המילה','Word evidence')+(w.part!=null?' · '+t('חלק ','Part ')+esc(w.part):'')+'</small>'+
      '<h2 dir="auto">'+esc(w.value)+'</h2><strong class="reason c'+w.code+'">'+check+'</strong>'+
      tools(w)+'<dl>'+detail(t('זמן','Time'),w.left!=null&&w.right!=null?clock(w.left,true)+' – '+clock(w.right,true):names[6])+
      detail(t('שיוך ראשון','Initial proposal'),voice(w.old))+detail(t('בדיקה נוספת','Second check'),voice(w.now))+
      detail(t('תמיכה משותפת','Shared support'),ms(w.agree))+
      detail(t('סיכון לחפיפה','Overlap risk'),ms(w.risk))+
      detail(t('גודל חלון','Window'),ms(w.bins))+
      (w.other.length?detail(t('אפשרויות בבדיקה','Voices considered'),w.other.map(voice).join(' · ')):'')+
      '</dl><p>'+t('הזמנים מעוגלים למקטעים של 10 אלפיות שנייה. בזמן חפיפה אין שיוך לאדם יחיד.',
        'Support uses 10 ms bins. Overlap withholds a single voice assignment.')+'</p>'+
      '<a class="source" href="'+data.atlas+'#e-'+(r+1)+'">'+t('בדיקת המקור באטלס','Review source in Atlas')+' ↗</a>';
    try{history.replaceState(null,'','#word-'+(id+1))}catch{}
  }
  function advance(dir){
    show(cursor+dir);
    $(dir>0?'#next':'#prev')?.focus({preventScroll:true});
  }
  document.addEventListener('click',e=>{
    const b=e.target.closest('button,canvas');if(!b)return;
    if(b.id==='single'||b.id==='excerpt'){listen(b.id==='single');return}
    if(b.id==='prev'||b.id==='next'){advance(b.id==='next'?1:-1);return}
    if(b.id==='language'){english=!english;frame();show(cursor);return}
    if(b.id==='reset'){track=filter=-1;term='';span=0;frame();refresh(0);return}
    const d=b.dataset;
    if(d.span!=null){span=Number(d.span);draw(words[hits[cursor]]);return}
    if(d.lane!=null){track=track===Number(d.lane)?-1:Number(d.lane);$('#track').value=String(track);refresh(0);return}
    if(d.word!=null||d.bar!=null){
      let target=Number(d.word);
      if(d.bar!=null){
        const lane=lanes[Number(d.bar)];if(!lane.length)return;
        const box=b.getBoundingClientRect(),ms=anchor+(e.clientX-box.left)/box.width*(span?Math.min(end,span):end);
        target=lane.reduce((a,z)=>Math.abs(words[a].start-ms)<=Math.abs(words[z].start-ms)?a:z);
      }
      const pos=hits.indexOf(target);
      if(pos>=0)show(pos);
      else{track=filter=-1;term='';frame();refresh(target)}
      if(d.word!=null)$('[data-word="'+target+'"]')?.focus({preventScroll:true});
    }
  });
  document.addEventListener('keydown',e=>{
    if(!hits.length||e.target.closest('input,select')||e.altKey||e.metaKey||e.ctrlKey)return;
    if(['j','k'].includes(e.key)){advance(e.key==='j'?1:-1);e.preventDefault()}
  });
  frame();refresh(init?Number(init[1])-1:0);
})();
