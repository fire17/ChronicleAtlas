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
