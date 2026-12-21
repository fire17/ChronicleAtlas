// The reader follows the same clock and citations as the spatial view.
let lastLine='',bookState='time',lastBook=null,bookLimit=32;
function lineAt(t0){
 let lo=0,hi=d.sources.length;
 while(lo<hi){
  const mid=(hi+lo)>>>1;
  if(d.sources[mid].time<=t0)lo=mid+1;else hi=mid;
 }
 // Prefer the most recently started active excerpt. A silence stays empty.
 for(let j=lo-1;j>=0;j--){
  const row=d.sources[j];
  if(row.end>=t0&&row.active)return row;
 }
 return null;
}
function subtitles(){
 const box=$('#spoken');
 const on=S.mode==='map'&&S.subtitles;
 const row=on?lineAt(S.point):null;
 const key=row?String(he)+row.id+'-'+row.rev:'';
 if(lastLine===key)return;
 lastLine=key;box.hidden=!row;
 $('#legend').classList.toggle('quiet',!!row);
 if(!row){box.replaceChildren();return}
 const status=row.verified?t('Reviewed wording','נוסח מאושר'):t('Machine transcript','תמלול מכונה');
 box.innerHTML=btn('open','<span class="nowLabel">'+clockLabel(row.time)+' · '+status+'</span><span dir="auto" class="nowText">'+esc(row.title)+'</span>',row.id,'spokenLine')+
   ib('subtitles','close',t('Hide transcript','הסתרת תמלול'));
}
function literalQuote(n){return n.proof.some(x=>x[2]===n.summary)}
function folio(){
 const book=$('#folio');
 const show=S.mode==='library';
 $('#stage').classList.toggle('reading',show);
 if(!show){book.hidden=true;return}
 book.hidden=false;
 const filter=S.tab==='insights'?S.filter:'';
 const cards=d.insights.filter(n=>n.active&&(S.tab!=='actions'||n.kind==='action')
   &&(!filter||filter==='k:'+n.kind||filter==='p:'+n.project));
 // Place each card at its first cited moment in the selected window.
 const notes=cards.map(n=>({n,first:n.refs.find(q=>q.active),root:ancestors(n)[0]}));
 notes.sort((a,b)=>(bookState==='topic'?a.root.order-b.root.order:0)||a.first.time-b.first.time||a.n.index-b.n.index);
 const key=[he,bookState,filter,S.tab,bookLimit,...notes.map(x=>x.n.index+'-'+x.first.si+'-'+x.n.hits)].join('/');
 if(lastBook===key)return;
 const scroll=book.scrollTop;
 lastBook=key;
 const toolbar='<div class="bookbar"><button data-act="home">'+icon('map',16)+t('Map','מפה')+'</button>'+
  '<div class="booktabs">'+[['time',t('By time','לפי זמן')],['topic',t('By topic','לפי נושא')]].map(([id,v])=>btn('arrange',v,id,'',pressed(bookState===id))).join('')+'</div></div>';
 let html='<div class="bookbody"><div class="eyebrow">'+(d.sources.length?esc(period(...bounds()))+' &nbsp; / &nbsp; ':'')+
        amount(notes.length,'entry','entries','רשומה אחת','רשומות')+'</div><h1>'+t('Conversation journal','יומן השיחה')+'</h1>';
 let section=null,last=null;
 for(const {n,first,root} of notes.slice(0,bookLimit)){
  const chapter=bookState==='topic'?root.title:stamp(first.time)+' · '+when(first.time).slice(0,2)+':00';
  if(chapter!==section){
   section=chapter;
   html+='<div class="chapter">'+bdi(chapter)+'<hr></div>';
  }
  const literal=literalQuote(n),edited=n.archive?.[first.si];
  const phrase=edited?edited[1]:first.title;
  const draft=edited?t('Earlier transcript','תמלול קודם'):first.verified?t('Reviewed wording','נוסח מאושר'):t('Machine transcript','תמלול מכונה');
  const summary=n.headline||n.parent?.parent?.title||n.parent?.title||kind(n);
  const interpret=literal?'':'<div class="journalText" dir="auto">'+esc(n.summary)+'</div>';
  const quoteText=literal&&n.proof.some(([idx,,text])=>idx===first.si&&text===n.summary)?n.summary:phrase;
  const source=draft;
  const prev=last&&n.related.some(a=>a[0]===last);
  html+='<article class="pageNote" data-tone="'+tone(n)+'"><div class="marginTime">'+
   btn('seek',clockLabel(first.time),first.id,'',hint(t('Show this moment','הצגת רגע זה')))+
   (first.audio?ib('listen','sound',t('Listen to original','השמעת מקור'),first.id):'')+'</div>'+
   '<div class="folioMain"><div class="byline">'+btn('open',dot(n)+bdi(n.parent?.title||root.title),n.parent?.id||root.id)+
    '<span>·</span>'+kind(n)+(prev?icon('link',14):'')+'</div>'+
   '<button class="entryBody" '+nav(n)+'><strong dir="auto">'+esc(summary)+'</strong>'+interpret+
   '<span class="fragment"><small>'+source+'</small><span dir="auto">'+esc(quoteText)+'</span></span></button>'+
   '<div class="booklinks">'+btn('open',icon('map',15)+t('Explore','פתיחה')+' · '+amount(n.hits,'source','sources','מקור אחד','מקורות'),n.id)+
    (n.related.length?'<span>'+amount(n.related.filter(x=>x[0].active).length,'linked entry','linked entries','רשומה קשורה אחת','רשומות קשורות')+'</span>':'')+
    (n.hits<n.refs.length?'<span>'+t('Partial evidence','ראיות חלקיות')+'</span>':'')+'</div></div></article>';
  last=n;
 }
 if(!notes.length)html+='<p class="empty">'+t('No entries here yet. Widen the time window or choose a different category.','אין רשומות בחלון הנבחר. נסו טווח רחב יותר או סוג אחר.')+'</p>';
 if(notes.length>bookLimit)html+=btn('continueBook',t('Read more','המשך קריאה')+' · '+num(notes.length-bookLimit),'','more');
 book.innerHTML=toolbar+html+'</div>';paintDOM(book);book.scrollTop=scroll;
}
