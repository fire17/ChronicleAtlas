const sky=$('#sky'),ctx=sky.getContext('2d',{alpha:true});
const cam={x:0,y:0,z:1},view={w:0,h:0,s:1,pixel:1,labels:[],marks:[],frame:0,tween:null};
function scaleCanvas(el){
 const r=el.getBoundingClientRect(),p=clamp(window.devicePixelRatio||1,1,2);
 const w=Math.round(r.width*p),h=Math.round(r.height*p);
 if(el.width!==w||el.height!==h){el.width=w;el.height=h}
 const c=el.getContext('2d');c.setTransform(p,0,0,p,0,0);
 return [r.width,r.height,p];
}
function resizeMap(force=false){
 if(!d)return;
 const [w,h,p]=scaleCanvas(sky);
 if(w<2||h<2)return;
 const last=d.w/d.h;
 view.w=w;view.h=h;view.pixel=p;
 const ratio=(w-48)/Math.max(80,h-98);
 const reposition=force||!d.w||Math.abs(ratio-last)>.16;
 if(reposition){
  const x=cam.x/(d.w||1),y=cam.y/(d.h||1);
  arrange(d,ratio);
  if(!force&&cam.z>1){cam.x=d.w*x;cam.y=d.h*y}
 }
 view.s=Math.max(.03,Math.min((w-28)/d.w,(h-88)/d.h));
 if(force||cam.z<=1){cam.x=d.w/2;cam.y=d.h/2;cam.z=1}
 drawSoon();
}
function drawSoon(){
 if(view.frame)return;
 view.frame=requestAnimationFrame(draw);
}
function transition(x,y,z,duration=520){
 z=clamp(z,.62,42);
 if(reduce()||!duration){
  Object.assign(cam,{x,y,z});view.tween=null;
 }else view.tween={x,y,z,from:{...cam},start:performance.now(),duration};
 drawSoon();
}
function fit(animate=true){transition(d.w/2,d.h/2,1,animate?470:0)}
function focusNode(n,instant=false){
 let z=n.type==='source'?16:n.type==='entry'?8:clamp(Math.min(d.w,d.h)/(2.55*n.extent),1.62,8);
 transition(n.x,n.y,z,instant?0:530);
}
function fitMany(nodes){
 const xs=nodes.map(n=>n.x),ys=nodes.map(n=>n.y);
 const a=Math.min(...xs),b=Math.max(...xs),c=Math.min(...ys),e=Math.max(...ys);
 transition((a+b)/2,(c+e)/2,clamp(Math.min((view.w-130)/Math.max(70,b-a),(view.h-148)/Math.max(70,e-c))/view.s,.76,5));
}
function zoomAt(f,x=view.w/2,y=view.h/2,animate=false){
 const z=clamp(cam.z*f,.62,42);
 const q=(1/cam.z-1/z)/view.s;
 transition(cam.x+(x-view.w/2)*q,cam.y+(y-view.h/2)*q,z,animate?230:0);
}
const xy=n=>[(n.x-cam.x)*view.s*cam.z+view.w/2,(n.y-cam.y)*view.s*cam.z+view.h/2];
function orb(c,x,y,r,col,opacity){
 if(!r||r<0)return;
 const g=c.createRadialGradient(x,y,0,x,y,r);
 g.addColorStop(0,col);g.addColorStop(.32,col+'69');g.addColorStop(1,col+'00');
 c.globalAlpha=opacity;c.fillStyle=g;c.fillRect(x-r,y-r,r*2,r*2);
}
function ball(c,x,y,r,col,op=1){
 c.globalAlpha=op;c.fillStyle=col;c.beginPath();c.arc(x,y,r,0,TAU);c.fill();
}
function curve(c,a,b,k=.12){
 const x=a.sx,y=a.sy,u=b.sx,v=b.sy;
 c.moveTo(x,y);
 c.quadraticCurveTo(.5*(x+u)+(y-v)*k,.5*(y+v)+(u-x)*k,u,v);
}
function visibleEdge(a,b,w,h){
 return a.active&&b.active&&!(Math.max(a.sx,b.sx)<-140||Math.min(a.sx,b.sx)>w+140||Math.max(a.sy,b.sy)<-110||Math.min(a.sy,b.sy)>h+110);
}
function draw(now){
 view.frame=0;
 if(!d||!view.w||S.mode==='library')return;
 if(view.tween){
  const to=view.tween,p=clamp((now-to.start)/to.duration,0,1),r=p*p*(3-2*p);
  cam.x=to.from.x+(to.x-to.from.x)*r;cam.y=to.from.y+(to.y-to.from.y)*r;
  cam.z=Math.exp(Math.log(to.from.z)*(1-r)+Math.log(to.z)*r);
  if(p===1)view.tween=null;else drawSoon();
 }
 const {w,h}=view,c=ctx,z=cam.z,sc=view.s*z;
 const sel=S.hover||S.selection,route=S.route?.map(k=>k.n),spotlit=new Set(route||[]);
 if(sel)spotlit.add(sel);
 if(S.around)for(const {row} of S.around)spotlit.add(row);
 const hot=!!(sel||route||S.around);
 const inside=n=>!hot||spotlit.has(n)||n.cluster||n.near;
 for(const n of d.nodes.values()){
  n.sx=(n.x-cam.x)*sc+w/2;n.sy=(n.y-cam.y)*sc+h/2;
  n.visible=n.active&&n.sx>-28&&n.sx<w+28&&n.sy>-28&&n.sy<h+28;
  n.near=false;n.cluster=false;
 }
 if(sel&&!route){
  for(const [u] of sel.links)u.near=true;
  for(const u of ancestors(sel))u.near=true;
  if(sel.type==='topic')for(const u of sel.refs)u.cluster=true;
  if(sel.type==='topic')for(const u of sel.cards)u.cluster=true;
 }
 c.clearRect(0,0,w,h);view.marks=[];view.labels=[];
 const focusVoices=S.mode==='voices';
 view.lens=false;
 if(focusVoices){voiceClock(c,w,h);return}
 const levelEl=$('#zoom .level');
 const newText=Math.round(z*100)+'%';
 if(levelEl&&levelEl.textContent!==newText)levelEl.textContent=newText;
 if(S.selection&&S.selection.type!=='topic'&&!S.trace&&!S.around&&!route&&z>(S.selection.type==='source'?5:2.5)){
  view.lens=true;lens(c,S.selection,w,h,cam);return;
 }
 c.save();
 c.lineWidth=1;c.strokeStyle='#8597b6';c.globalAlpha=.052;
 const sx=(d.w*.5-cam.x)*sc+w/2,sy=(d.h*.5-cam.y)*sc+h/2;
 for(const radius of [.2,.36,.52,.71]){
  c.beginPath();c.ellipse(sx,sy,d.w*radius*sc,d.h*radius*sc,-.16,0,TAU);c.stroke();
 }
 for(const g of d.groups)if(g.active){
  const r=g.radius*sc*1.54;
  if(g.sx+r<0||g.sy+r<0||g.sx-r>w||g.sy-r>h)continue;
  orb(c,g.sx,g.sy,Math.min(r,1200),tone(g),hot&&!inside(g)?.038:.115);
 }
 // Faint source filaments. One dot per excerpt, each attached to its actual index heading.
 for(const a of d.entries)if(a.active&&a.primary.length){
  c.beginPath();let drawn=false;
  for(const b of a.primary)if(visibleEdge(a,b,w,h)){
   curve(c,a,b,.14);drawn=true;
  }
  if(drawn){
   c.globalAlpha=hot&&!inside(a)?.035:z>4?.19:.085;c.lineWidth=.55;
   c.strokeStyle=tone(a);c.stroke();
  }
 }
 // Cross-topic citations are separate from authored card-to-card links.
 c.beginPath();
 for(const [a,b] of d.cross){
  if(!visibleEdge(a,b,w,h)||a.group===b.group||hot&&!inside(a)&&!inside(b))continue;
  const ap=a.group||a,bp=b.group||b;
  c.moveTo(a.sx,a.sy);
  c.bezierCurveTo(.58*ap.sx+.42*a.sx,.58*ap.sy+.42*a.sy-35,
    .6*bp.sx+.4*b.sx,.6*bp.sy+.4*b.sy-35,b.sx,b.sy);
 }
 c.strokeStyle='#a6bfe9';c.lineWidth=.59;c.globalAlpha=hot?.14:.053;c.stroke();
 for(const a of [...d.topics,...d.entries]){
  const b=a.parent;if(!b||!visibleEdge(a,b,w,h))continue;
  const lit=inside(a)&&inside(b);
  c.globalAlpha=!lit?.063:a.hub?.44:a.type==='topic'?.36:a.nav?.195:.51;
  c.lineWidth=a.hub?1.24:a.type==='topic'?.94:a.nav?.53:.9;
  c.strokeStyle=tone(a);c.beginPath();curve(c,a,b,a.shine*.4-.2);c.stroke();
 }
 for(const [a,b] of d.records)if(visibleEdge(a,b,w,h)){
  const lit=inside(a)&&inside(b);
  const g=c.createLinearGradient(a.sx,a.sy,b.sx,b.sy);
  g.addColorStop(0,tone(a));g.addColorStop(1,tone(b));c.strokeStyle=g;
  c.globalAlpha=lit?(hot?.86:.41):.045;c.lineWidth=lit&&hot?1.6:.94;
  c.beginPath();curve(c,a,b,(.5-a.shine)*.55);c.stroke();
 }
 if(sel?.active){
  c.strokeStyle=tone(sel);
  for(const [u,rel] of sel.links){
   if(!visibleEdge(sel,u,w,h))continue;
   c.beginPath();curve(c,sel,u,.09);
   c.globalAlpha=rel==='citation'?.56:.85;c.lineWidth=rel==='citation'?.88:1.4;c.stroke();
  }
 }
 if(route||S.around){
  c.setLineDash(route?[]:[5,6]);c.strokeStyle='#ffdda5';c.globalAlpha=.96;c.lineWidth=2.2;
  c.beginPath();
  if(route)for(let i=1;i<route.length;i++)curve(c,route[i-1],route[i],.08);
  if(S.around)for(const {row} of S.around)curve(c,S.selection,row,.12);
  c.stroke();c.setLineDash([]);
 }
 for(const a of d.sources)if(a.visible){
  const color=focusVoices?voiceColor(a):tone(a);
  const lit=inside(a),r=clamp((.49+.72*a.shine)*Math.pow(z,.36),.51,3.7);
  const flash=S.playing&&S.point-a.time<65000;
  if(flash)orb(c,a.sx,a.sy,12,color,.5);
  ball(c,a.sx,a.sy,flash?2.5:r,color,lit?.28+a.shine*.59:.112);
  if(z>3||sel===a||spotlit.has(a))view.marks.push([a,Math.max(4.7,r+2.3),0]);
 }
 for(const a of d.entries)if(a.visible){
  const r=a.nav?clamp(1.15*Math.pow(z,.4),1,3.2):clamp(2.65*Math.pow(z,.32),2.1,5.4);
  const col=tone(a),lit=inside(a);
  if(a.nav){
   ball(c,a.sx,a.sy,r,col,lit?.75:.14);
   if(z>2.5||spotlit.has(a))view.marks.push([a,5,1]);
  }else{
   if(lit)orb(c,a.sx,a.sy,4.3*r,col,.28);
   c.globalAlpha=lit?.98:.25;c.fillStyle=lit?'#fff3d9':col;
   c.beginPath();c.moveTo(a.sx-r*1.25,a.sy);c.lineTo(a.sx,a.sy+r*1.25);c.lineTo(a.sx+r*1.25,a.sy);c.lineTo(a.sx,a.sy-r*1.25);c.closePath();c.fill();
   view.marks.push([a,Math.max(7,r*2),2]);
  }
 }
 for(const a of d.topics)if(a.visible){
  const r=clamp((a.hub?4.7:2.3)+Math.log2(1+a.hits)*.29+(z-1)*.42,2.3,11);
  const lit=inside(a);
  if(lit)orb(c,a.sx,a.sy,r*(a.hub?5:3),tone(a),a.hub?.57:.34);
  if(a.hub||z>2.5){
   c.strokeStyle=tone(a);c.lineWidth=1;c.globalAlpha=lit?.54:.19;
   c.beginPath();c.arc(a.sx,a.sy,r+4,0,TAU);c.stroke();
  }
  ball(c,a.sx,a.sy,r,tone(a),lit?.99:.34);
  ball(c,a.sx-.12*r,a.sy-.18*r,r*.55,'#fff8ee',lit?.94:.29);
  view.marks.push([a,Math.max(r+5,9),3]);
 }
 for(const a of spotlit)if(a.visible){
  c.lineWidth=1.5;c.strokeStyle='#ffe2ae';c.globalAlpha=.94;c.beginPath();c.arc(a.sx,a.sy,a.hub?16:11,0,TAU);c.stroke();
  if(a.type==='source')ball(c,a.sx,a.sy,3.8,'#ffdfab');
 }
 labelsOn(c,spotlit,w,h,z,hot);
 c.restore();
}
function labelsOn(c,spotlit,w,h,z,hot){
 const placed=view.labels,seen=new Set(),sm=w<580;
 const limit=sm?(z<1.7?10:13):Math.min(43,Math.max(14,Math.floor(w*h/21900)));
 const items=[...spotlit,...d.order.filter(n=>n.near),...d.order];
 for(const n of items){
  if(!n.visible||seen.has(n))continue;
  seen.add(n);
  const must=spotlit.has(n);
  if(!must&&((!n.hub&&n.type==='topic'&&z<1.54&&!n.near)||(n.type==='entry'&&z<2.3&&!n.near)))continue;
  if(!must&&hot&&n.type==='entry'&&!n.near&&!n.cluster)continue;
  const major=n.hub||must,px=major?(sm?13:15):sm?11.5:12.4;
  const title=shorten(n.type==='source'?when(n.time):n.nav?when(n.refs[0]?.time||0):n.title,sm?18:31);
  c.font=(major?'600 ':'500 ')+px+'px '+font;
  const l=c.measureText(title).width;
  const tw=l+(major?20:12),th=major?28:21;
  const x=n.sx,y=n.sy,margin=major?16:10;
  let box=null;
  for(const [a,b] of [[x-tw/2,y+margin],[x-tw/2,y-th-margin],[x+margin,y-th/2],[x-margin-tw,y-th/2]]){
   const left=clamp(a,6,w-tw-6);
   if(b<6||b+th>h-9||b<64&&left+tw>0&&left<Math.min(w*.5,320)||b<65&&left+tw>w-164||
      b+th>h-53&&(left+tw>w-176||left<(sm?76:218)))continue;
   if(placed.some(q=>q.x<left+tw+5&&q.x+q.w+5>left&&q.y<b+th+3&&q.y+q.h+3>b))continue;
   if(!must&&view.marks.some(([m,,rank])=>m!==n&&rank===3&&m.hub&&m.sx>left-7&&m.sx<left+tw+7&&m.sy>b-7&&m.sy<b+th+7))continue;
   box={x:left,y:b,w:tw,h:th,n};break;
  }
  if(!box)continue;
  placed.push(box);
  const alpha=hot&&!(must||n.near||n.cluster)?.48:1;
  c.beginPath();c.roundRect(box.x,box.y,tw,th,major?8:5);
  c.fillStyle=must?'#402e1c':'#09111f';c.globalAlpha=alpha*(major?.93:.78);c.fill();
  if(major){c.strokeStyle=must?'#ffe3ae':tone(n);c.globalAlpha=alpha*(must?.95:.32);c.lineWidth=1;c.stroke()}
  c.textAlign='center';c.textBaseline='middle';c.direction=/[\u0590-\u08ff]/.test(title)?'rtl':'ltr';
  c.fillStyle=must?'#ffe1a7':major?tone(n):'#e6e9ef';c.globalAlpha=alpha;
  c.fillText(title,box.x+tw/2,box.y+th/2+.65);
  if(placed.length>=limit)break;
 }
}
function pick(x,y,wide=false){
 for(const q of view.labels)if(q.x<=x&&q.x+q.w>=x&&q.y<=y&&q.y+q.h>=y)return q.n;
 let best=Infinity,ans=null;
 for(const [n,r,rank] of view.marks){
  const gap=Math.hypot(n.sx-x,n.sy-y);
  if(gap>r+(wide?6:0))continue;
  const v=gap/(r+2)-rank*.048;
  if(v<best){best=v;ans=n}
 }
 return ans;
}
