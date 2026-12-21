// An evidence lens keeps immediately connected sources in frame regardless of
// their position on the global map. Edges are never inferred from screen distance.
function lens(c,focus,w,h,cam){
 const base=focus.type==='source'?16:8;
 const scale=cam.z/base;
 const cx=focus.sx,cy=focus.sy;
 const rows=focus.links.filter(([n])=>n.active)
   .sort(([a],[b])=>Number(!!a.nav)-Number(!!b.nav)||a.index-b.index);
 const cap=w<580?10:18;
 const cells=rows.slice(0,cap);
 const a=Math.max(80,Math.min(w*.366,(h-60)*.63))*scale,b=Math.max(50,Math.min((h-132)*.39,w*.43))*scale;
 const compact=w<550||h<405;
 const labels=[];
 const k=clamp((scale-.24)*1.45,0,1);
 c.save();
 c.globalAlpha=k;c.textAlign='center';c.textBaseline='middle';
 orb(c,cx,cy,a*1.65,tone(focus),.13*k);
 for(const mult of [.49,.96,1.22]){
  c.globalAlpha=.18*k;c.strokeStyle=tone(focus);c.lineWidth=.7;
  c.beginPath();c.ellipse(cx,cy,a*mult,b*mult,0,0,TAU);c.stroke();
 }
 for(const [i,[n,rel]] of cells.entries()){
  const phi=TAU*i/cells.length-Math.PI/2;
  const rad=cells.length>8?(i%2?.77:1.13):1;
  const x=n.sx=cx+Math.cos(phi)*a*rad,y=n.sy=cy+Math.sin(phi)*b*rad;
  const highlighted=n===S.hover;
  const col=tone(n);
  const line=c.createLinearGradient(cx,cy,x,y);
  line.addColorStop(0,tone(focus));line.addColorStop(1,col);
  c.lineWidth=highlighted?2:1.2;c.strokeStyle=line;c.globalAlpha=k*(highlighted?.92:.62);
  c.beginPath();curve(c,focus,n,.09);c.stroke();
  const label=n.type==='source'?when(n.time):nameOf(n,compact?14:27);
  const sub=n.type==='source'?t('Source','מקור'):n.type==='topic'?kind(n):n.nav?t('Index','מפתח'):rel==='related'?t('Related','קשור'):kind(n);
  labels.push({n,label,sub,x,y,col});
 }
 labels.push({n:focus,label:focus.type==='source'?when(focus.time):nameOf(focus,compact?16:31),
   sub:kind(focus),x:cx,y:cy,col:'#ffdfab'});
 const boxes=[];
 for(const {n,label,sub,x,y,col} of labels.reverse()){
  const principal=n===focus,lit=principal||S.hover===n;
  const sz=principal?(compact?14:17):compact?11.5:13;
  const r=principal?10:6;
  const ft='600 '+sz+'px '+font;
  c.font=ft;
  const bw=Math.min(w-12,Math.max(75,c.measureText(label).width+24,c.measureText(sub).width+15));
  const bh=principal?55:compact?33:45;
  let xx=clamp(x-bw/2,5,w-bw-5),yy=y+13;
  for(const top of [yy,y-bh-13]){
   if(top<46||top+bh>h-40)continue;
   if(boxes.some(q=>q.x<xx+bw+3&&q.x+q.w+3>xx&&q.y<top+bh+3&&q.y+q.h+3>top))continue;
   yy=top;break;
  }
  orb(c,x,y,r*4,col,k*(lit?.69:.34));
  ball(c,x,y,r,col,k);
  ball(c,x,y,r*.5,'#fff2d9',k);
  view.marks.push([n,r+6,2]);
  if(x<0||x>w||y<0||y>h||!principal&&(
    boxes.some(q=>q.x<xx+bw+3&&q.x+q.w+3>xx&&q.y<yy+bh+3&&q.y+q.h+3>yy)||
    yy<45||yy+bh>h-33))continue;
  const box={n,x:xx,y:yy,w:bw,h:bh};
  boxes.push(box);view.labels.push(box);
  c.beginPath();c.roundRect(xx,yy,bw,bh,10);
  c.fillStyle=principal?'#342a21':'#111c2b';c.globalAlpha=k*.98;c.fill();
  c.lineWidth=1;c.strokeStyle=col;c.globalAlpha=k*(lit?.85:.29);c.stroke();
  c.globalAlpha=k;c.fillStyle=col;
  const middle=xx+bw/2,detail=principal||!compact;
  if(detail){
   c.font='500 11px '+font;c.fillText(sub,middle,yy+12,bw-12);
  }
  c.fillStyle='#f6f6f7';c.font=ft;c.direction=/[\u0590-\u08ff]/.test(label)?'rtl':'ltr';
  c.fillText(label,middle,yy+(detail?bh*.69:bh*.5),bw-12);
 }
 c.restore();
}
// Time is clockwise. Rings count transcript units per time bin, including
// withheld units. They do not claim continuous speaker presence.
let wheelData=null;
function voiceClock(c,w,h){
 const cx=w/2,cy=h/2+4;
 const r=Math.max(55,Math.min(w*.41,(h-148)*.5));
 const n=clamp(Math.round(r*1.28),72,360);
 const duration=d.end-d.start,part=duration/n;
 if(wheelData?.d!==d||wheelData.n!==n){
  const names=Array.from(d.voices.values());
  const rings=names.map(a=>({name:a.name,color:a.color}));
  rings.push({name:'overlap',color:'#ff857e'},{name:'unknown',color:'#758397'});
  for(const ring of rings){ring.val=new Uint32Array(n);ring.rows=new Array(n)}
  const m=new Map(names.map((a,i)=>[a.name,i]));
  for(const s of d.sources){
   const j=clamp(Math.floor((s.time-d.start)/part),0,n-1);
   for(const [who,reason,count] of s.checks){
    const entry=rings[who?m.get(who):rings.length-(reason==='overlap'?2:1)];
    entry.val[j]+=count;
    if(!entry.rows[j])entry.rows[j]=s;
   }
  }
  wheelData={d,n,rings,peak:Math.max(1,...rings.map(r=>Math.max(...r.val)))};
 }
 const {rings,peak}=wheelData;
 const width=r*.58/rings.length;
 const [low,hi]=bounds(),from=(low-d.start)/duration,to=(hi-d.start)/duration;
 const angle=t=>-.5*Math.PI+.044+t*(TAU-.088);
 c.save();c.translate(cx,cy);
 orb(c,0,0,r*1.43,'#6599eb',.15);
 const ring=(radius,start,end,color,thick,alpha)=>{
  c.lineWidth=thick;c.strokeStyle=color;c.globalAlpha=alpha;
  c.beginPath();c.arc(0,0,radius,start,end);c.stroke();
 };
 for(const [i,a] of rings.entries()){
  const radius=r-width*(i+.5),highlight=!S.voice||a.name===S.voice;
  ring(radius,angle(0),angle(1),a.color,width*.85,.054);
  for(let j=0;j<n;j++){
   const frac=j/n;
   if(!a.val[j])continue;
   const partOn=frac<=to&&(j+1)/n>=from;
   const strength=Math.sqrt(a.val[j]/peak);
   ring(radius,angle(frac),angle((j+.82)/n),a.color,width*(.25+.68*strength),
    partOn?(highlight?.32+.68*strength:.105):.11);
  }
 }
 c.direction='ltr';c.textAlign='center';c.textBaseline='middle';
 for(let i=0;i<=96;i++){
  const theta=angle(i/96),large=i%12===0;
  c.save();c.rotate(theta);c.fillStyle='#c9d5e7';c.globalAlpha=large?.8:.39;
  c.fillRect(r+3,0,large?7:3,1);c.restore();
  if(large&&i!==96){
   const label=duration<86400000?when(d.start+i/96*duration).slice(0,5):stamp(d.start+i/96*duration);
   const dist=r+25;c.fillStyle='#c7d1e0';c.font='11px '+font;c.globalAlpha=.92;
   c.fillText(label,dist*Math.cos(theta),dist*Math.sin(theta));
  }
 }
 const active=wheelData.hover;
 const current=active?active.frac:to;
 const a=angle(current);
 c.save();c.rotate(a);c.globalAlpha=1;c.fillStyle='#ffe0ac';
 c.fillRect(r*.4,-.8,r*.66,1.6);ball(c,r*1.046,0,3.4,'#ffe0ac');c.restore();
 ring(r*.38,0,TAU,'#fff6ce',.9,.27);
 c.globalAlpha=1;c.fillStyle='#f3d7a5';c.font='500 '+clamp(r*.113,12,25)+'px '+font;
 c.fillText(when(d.start+current*duration),0,-4,r*.69);
 c.fillStyle='#c7d1e0';c.font='12px '+font;
 const label=active?active.name+' · '+active.count:stamp(S.point);
 c.fillText(label,0,16,r*.68);
 c.restore();
 Object.assign(wheelData,{cx,cy,r,width,part});
}
function voiceAt(p){
 const z=wheelData;
 if(!z||d!==z.d)return null;
 const dx=p.x-z.cx,dy=p.y-z.cy;
 const i=Math.floor((z.r-Math.hypot(dx,dy))/z.width);
 const ring=z.rings[i];if(!ring)return null;
 const frac=clamp(((Math.atan2(dy,dx)+Math.PI/2+TAU)%TAU-.044)/(TAU-.088),0,.99999);
 const j=Math.floor(z.n*frac);
 const name=i===z.rings.length-1?t('Unassigned','ללא שיוך'):i===z.rings.length-2?t('Overlap risk','חשד לחפיפה'):ring.name;
 return {name,frac,count:ring.val[j],row:ring.rows[j]};
}
