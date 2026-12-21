'use strict';
/**
 * A time cursor over a half-open window of speech timestamps. The source may be a sorted
 * in-memory snapshot or an indexed native lookup. Equal timestamps always move together.
 * Playback timing is controlled by the view. This class never opens audio or owns a timer.
 */
class AtlasReplay {
  constructor({from,to,times,lookup,at,overview=false}){
    this.from=from;this.to=to;this.overview=overview;
    if(lookup)this.lookup=lookup;
    else {
      const sorted=times.filter(t=>t>=from&&t<to);
      this.lookup=(time,forward)=>{
        let lo=0,hi=sorted.length;
        while(lo<hi){
          const m=(lo+hi)>>>1;
          if(sorted[m]<time||(!forward&&sorted[m]===time))lo=m+1;else hi=m;
        }
        return sorted[forward?lo:lo-1]??null;
      };
    }
    this.first=this.lookup(from,true);
    this.last=this.lookup(to-1,false);
    this.at=Number.isFinite(at)&&at>=from&&at<to?at:this.first??from;
  }
  seek(time){
    this.at=Math.max(this.from,Math.min(this.to-1,Math.floor(time)));
  }
  step(forward,automatic=false){
    if(this.first===null||(forward?this.at>=this.last:this.at<=this.first))return false;
    const previous=this.at;
    if(forward&&automatic&&this.overview){
      // At most 90 bins per selected interval, skipping silence between bins.
      const target=this.at+Math.max(1,Math.ceil((this.last-this.first)/90));
      this.at=this.lookup(target,true)??this.last;
    }else {
      const next=this.lookup(this.at+(forward?1:-1),forward);
      if(next===null)return false;
      this.at=next;
    }
    return this.at!==previous;
  }
}

/**
 * Accumulate a bounded native metadata projection without retaining speaker labels,
 * transcripts or audio. The final index is usable only when every page is present.
 * Keys are stable even when simultaneous utterances cross page boundaries.
 */
class AtlasReplayIndex {
  static allowed(n){return Number.isSafeInteger(n)&&n>0&&n<=20000}
  constructor(from,to,count){
    this.from=from;this.to=to;this.count=count;
    this.rows=[];this.after=null;this.paths=new Map();this.chars=0;this.pages=0;
  }
  static compare(a,b){
    return a[0]-b[0]||(a[1]===b[1]?a[2]-b[2]:a[1]<b[1]?-1:1);
  }
  add(page){
    const check=ok=>{if(!ok)throw Error('Replay metadata unavailable')};
    check(AtlasReplayIndex.allowed(this.count)&&++this.pages<=96&&page?.ok&&
      Array.isArray(page.rows)&&page.rows.length>0&&page.rows.length<=512&&
      Array.isArray(page.keys)&&page.keys.length===page.rows.length&&typeof page.more==='boolean'&&
      Array.isArray(page.paths)&&page.paths.length<=4096);
    const dictionary=page.paths.map(path=>{
      check(Array.isArray(path)&&path.length>0&&path.length<=6&&path.every(label=>
        typeof label==='string'&&label.length>0&&label.length<=80));
      const signature=JSON.stringify(path);
      if(!this.paths.has(signature)){
        this.chars+=signature.length;
        check(this.chars<=2000000&&this.paths.size<16000);
        this.paths.set(signature,path);
      }
      return this.paths.get(signature);
    });
    const before=this.rows.length;
    for(let i=0;i<page.rows.length;i++){
      const values=page.rows[i],pair=page.keys[i];
      check(Array.isArray(values)&&values.length>0&&values.length<=9&&
        Number.isSafeInteger(values[0])&&values[0]>=this.from&&values[0]<this.to&&
        Array.isArray(pair)&&pair.length===2&&typeof pair[0]==='string'&&pair[0].length>0&&
        Number.isSafeInteger(pair[1]));
      const key=[values[0],...pair],delta=this.after?AtlasReplayIndex.compare(key,this.after):1;
      if(delta===0&&i===0)continue;
      check(delta>0);
      const topics=values.slice(1).map(id=>{
        check(Number.isInteger(id)&&id>=0&&id<dictionary.length);
        return dictionary[id];
      });
      this.rows.push({startedAt:key[0],topics});this.after=key;
    }
    check(this.rows.length>before&&this.rows.length<=this.count);
    if(!page.more){check(this.rows.length===this.count);return true}
    check(this.rows.length<this.count&&Array.isArray(page.next)&&page.next.length===3&&
      page.next.every((v,i)=>v===this.after[i]));
    return false;
  }
}

/**
 * Sparse postings for one map projection. At most six roots, thirty satellites and fifteen
 * edges retain row positions. The complete tree is available through the separate list view.
 * A position points at one source regardless of how many paths share the same prefix.
 */
class AtlasTopicHistory {
  static bound(values,target){
    let lo=0,hi=values.length;
    while(lo<hi){
      const mid=(lo+hi)>>>1;
      if(values[mid]<target)lo=mid+1;else hi=mid;
    }
    return lo;
  }
  constructor(rows,prefix,ranked,leaves,from,first,last){
    this.rows=rows;this.first=first;this.last=last;this.bins=32;
    this.before=0;
    while(this.before<rows.length&&rows[this.before].startedAt<from)this.before++;
    const level=prefix.length;
    const matching=path=>path.length>level&&prefix.every((part,i)=>path[i]===part);
    const slots=ranked.slice(0,6).map(([name])=>name);
    // Include the opening topic even when it is rare. Colors and locations stay fixed when
    // scrubbing in either direction, independently of changing topic frequencies.
    if(ranked.length>6){
      for(let i=this.before;i<rows.length;i++){
        const initial=rows[i].topics.find(matching);
        if(initial){
          if(!slots.includes(initial[level]))slots[5]=initial[level];
          break;
        }
      }
    }
    this.lanes=slots.map((name,id)=>({
      id,name,positions:[],bins:new Uint32Array(this.bins),
      children:new Map(leaves(name).slice(0,5).map(([child])=>[child,[]]))
    }));
    const chosen=new Map(this.lanes.map(lane=>[lane.name,lane]));
    this.pairs=Array.from({length:36},()=>[]);
    const firstSeen=new Set(),openings=[];
    for(let i=0;i<rows.length;i++){
      const row=rows[i];
      let mask=0;
      for(const path of row.topics){
        if(!matching(path))continue;
        const name=path[level],lane=chosen.get(name);
        if(!firstSeen.has(name)){firstSeen.add(name);openings.push(i)}
        if(!lane)continue;
        const bit=1<<lane.id;
        if(!(mask&bit)){
          lane.positions.push(i);mask|=bit;
          if(i>=this.before){
            const x=(row.startedAt-first)/Math.max(1,last-first);
            lane.bins[Math.min(this.bins-1,Math.floor(this.bins*x))]++;
          }
        }
        const child=lane.children.get(path[level+1]);
        if(child&&child.at(-1)!==i)child.push(i);
      }
      if(mask&(mask-1)){
        for(let a=0;a<slots.length;a++)if(mask&(1<<a))
          for(let b=a+1;b<slots.length;b++)if(mask&(1<<b))this.pairs[6*a+b].push(i);
      }
    }
    this.openings=Uint32Array.from(openings);
    this.pairs=this.pairs.map(list=>Uint32Array.from(list));
    for(const lane of this.lanes){
      lane.positions=Uint32Array.from(lane.positions);
      lane.before=AtlasTopicHistory.bound(lane.positions,this.before);
      lane.peak=Math.max(1,...lane.bins);
      for(const [key,values] of lane.children)lane.children.set(key,Uint32Array.from(values));
    }
  }
  stopAt(ms){
    let lo=0,hi=this.rows.length;
    while(lo<hi){
      const mid=(lo+hi)>>>1;
      if(this.rows[mid].startedAt<=ms)lo=mid+1;else hi=mid;
    }
    return lo;
  }
  total(stop){return AtlasTopicHistory.bound(this.openings,stop)}
  edge(a,b,stop){return AtlasTopicHistory.bound(this.pairs[6*Math.min(a,b)+Math.max(a,b)],stop)}
  active(stop){
    return this.lanes.map(lane=>[lane.name,AtlasTopicHistory.bound(lane.positions,stop),lane.id]).filter(row=>row[1]);
  }
  children(slot,stop){
    return Array.from(this.lanes[slot].children,([key,list])=>[key,AtlasTopicHistory.bound(list,stop)]).filter(row=>row[1]);
  }
  time(slot,at,direction){
    const lane=this.lanes[slot],positions=lane.positions;
    if(lane.before===positions.length)return null;
    const value=i=>this.rows[positions[i]].startedAt;
    if(direction==='first')return value(lane.before);
    if(direction==='last')return value(positions.length-1);
    let lo=lane.before,hi=positions.length;
    while(lo<hi){
      const mid=(lo+hi)>>>1;
      if(value(mid)<at||direction==='next'&&value(mid)===at)lo=mid+1;else hi=mid;
    }
    if(direction==='next')return value(lo===positions.length?lane.before:lo);
    if(direction==='prev')return value(lo===lane.before?positions.length-1:lo-1);
    if(lo===positions.length)return value(lo-1);
    if(lo===lane.before)return value(lo);
    return at-value(lo-1)<=value(lo)-at?value(lo-1):value(lo);
  }
}
