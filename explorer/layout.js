// Stable positions keep a topic in the same place while time changes.
const TAU=Math.PI*2;
function noise(key,salt=0){
 let a=2166136261^salt;
 for(let j=0;j<key.length;j++)a=Math.imul(a^key.charCodeAt(j),16777619);
 a=Math.imul(a^(a>>>16),2246822507);a=Math.imul(a^(a>>>13),3266489909);
 return ((a^(a>>>16))>>>0)/4294967296;
}
const landscape=[
 [.465,.488],[.770,.264],[.230,.645],[.685,.72],[.249,.241],[.494,.172],
 [.454,.800],[.890,.551],[.088,.391],[.621,.43],[.319,.428],[.868,.833],
 [.120,.852],[.386,.306],[.551,.659],[.059,.66],[.942,.317],[.661,.094],[.327,.92],[.905,.114]
];
const portrait=[
 [.46,.475],[.713,.231],[.233,.687],[.701,.744],[.223,.245],[.43,.10],
 [.47,.877],[.83,.503],[.126,.455],[.614,.366],[.29,.398],[.85,.89],[.102,.837],
 [.377,.303],[.53,.616],[.069,.559],[.931,.368],[.737,.073],[.25,.942],[.918,.129]
];
function arrange(world,aspect){
 const {groups,entries,sources,topics}=world;
 const h=1000,w=h*clamp(aspect,.66,2.2);
 world.w=w;world.h=h;
 const anchors=w<h?portrait:landscape;
 const N=groups.length,weak=Object.create(null);
 for(let i=0;i<N;i++){
  const g=groups[i],orbits=i<anchors.length?anchors[i]:[.5+.44*Math.cos(i*2.4),.5+.42*Math.sin(i*2.4)];
  g.x=(N===1?.5:N<=4?[.34,.738,.34,.696][i]:orbits[0])*w;
  g.y=(N===1?.5:N<=4?[.388,.62,.79,.185][i]:orbits[1])*h;
  const weight=Math.max(3,g.refs.length-g.kids.reduce((s,k)=>s+(k.hub?k.refs.length:0),0));
  weak[g.id]=weight;
  const u=Math.min(w,h);
  g.radius=N===1?.424*u:N<=4?.216*u:clamp(.201*Math.pow(weight/Math.max(10,...groups.map(q=>q.refs.length*.42)),.32),.046,.202)*Math.sqrt(w*h)*.89;
  if(i===0&&g.kids.some(x=>x.hub))g.radius=.075*u;
  g.radius=Math.min(g.radius,.95*Math.min(g.x,w-g.x,g.y,h-g.y));
 }
 // A small local packing pass reserves margins for the text layer and avoids shifting the whole graph.
 for(let k=0;k<19;k++)for(let i=0;i<N;i++){
  const a=groups[i];
  for(let j=i+1;j<N;j++){
   const b=groups[j],dx=b.x-a.x,dy=b.y-a.y,len=Math.hypot(dx,dy)||1,goal=(a.radius+b.radius)*.935+14;
   if(len>=goal)continue;
   const delta=(goal-len)/len*.3,part=b.radius/(a.radius+b.radius);
   a.x-=dx*delta*part;a.y-=dy*delta*part;
   b.x+=dx*delta*(1-part);b.y+=dy*delta*(1-part);
  }
  a.x=clamp(a.x,a.radius*.91+16,w-a.radius*.91-16);
  a.y=clamp(a.y,a.radius*.91+12,h-a.radius*.91-12);
 }
 function place(p,r,phase,depth){
  const kids=p.kids.filter(k=>!k.hub),n=kids.length;
  p.extent=r;
  const total=kids.reduce((sum,k)=>sum+Math.sqrt(k.refs.length+3),0);let off=0;
  for(const [j,k] of kids.entries()){
   const span=Math.sqrt(k.refs.length+3)/total;
   const theta=phase+TAU*(off+span/2);off+=span;
   const dist=r*(n===1?.245:n===2?.54:.62+.17*(j%2));
   k.x=p.x+dist*Math.cos(theta)*1.055;
   k.y=p.y+dist*Math.sin(theta)*.935;
   const size=r*(n===1?.84:Math.min(.59,Math.sqrt(span)*1.19));
   place(k,size,theta+Math.PI+1.3*noise(k.id,8),depth+1);
  }
  const members=p.members.slice().sort((a,b)=>a.nav-b.nav||a.index-b.index);
  for(const [i,a] of members.entries()){
   const theta=phase+i*2.39996+.37*noise(a.id,11);
   const dist=Math.max(14,r*(kids.length?.58:1.06))*(.15+.81*Math.sqrt((i+.42)/members.length));
   a.x=p.x+dist*Math.cos(theta);a.y=p.y+dist*Math.sin(theta)*.92;
   const size=clamp(r/Math.sqrt(members.length+1)*1.18,4,42);
   a.extent=size;
   for(const [j,row] of a.primary.entries()){
    const angle=theta+2.39996*j+noise(row.id,7)*.86;
    const u=size*(.23+Math.sqrt((j+.6)/a.primary.length)*(.56+noise(row.id,16)*.62));
    row.x=a.x+Math.cos(angle)*u;row.y=a.y+Math.sin(angle)*u*.88;
   }
  }
 }
 for(const g of groups)place(g,g.radius,noise(g.id)*TAU,0);
 for(const a of [...entries,...sources]){
  if(a.parent)continue;
  const rad=Math.min(w,h)*.21*Math.sqrt(noise(a.id,77)),angle=noise(a.id,37)*TAU;
  a.x=w*.5+Math.cos(angle)*rad;a.y=h*.5+Math.sin(angle)*rad;
 }
 for(const n of world.nodes.values()){
  n.x=clamp(n.x,5,w-5);n.y=clamp(n.y,5,h-5);
  n.shine=noise(n.id,43);
 }
 // Explicit edges remain distinct. Long-distance marks follow a curve through the two local clusters.
 const cross=[];
 for(const a of entries)if(!a.nav)for(const b of a.refs)if(b.parent!==a)cross.push([a,b]);
 world.cross=cross;
 world.order=[...groups,...topics.filter(n=>!n.hub).sort((a,b)=>b.refs.length-a.refs.length),...world.insights];
}
function moveGroup(n,x,y){
 const dx=x-n.x,dy=y-n.y;
 const visit=k=>{
  k.x+=dx;k.y+=dy;
  for(const v of [...k.kids,...k.members,...k.primary]){
   if(v.parent===k&&!v.hub)visit(v);
  }
 };
 visit(n);
}
