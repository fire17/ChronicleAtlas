'use strict';
// The exporter includes this script in the local snapshot only. No fetch, cookies or persistent storage.
window.AtlasArchive=(()=>{
  const settings=JSON.parse(document.getElementById('atlas-settings').textContent);
  const rows=[],anchors=[],days=new Map(),projects=new Map(),sessions=new Set();
  const media=new Map(settings.media.map(p=>[JSON.stringify([p.sessionId,String(p.part)]),p]));
  function add(index,key,row){
    let group=index.get(key);
    if(!group){group={key,n:0,actions:0,first:row.startedAt,last:row.startedAt};index.set(key,group)}
    group.n++;
    if(row.kind==='action')group.actions++;
    group.first=Math.min(group.first,row.startedAt);
    group.last=Math.max(group.last,row.startedAt);
  }
  let actionCount=0;
  for(const chunk of document.querySelectorAll('script.atlas-data')){
    for(const row of JSON.parse(chunk.textContent)){
      row.anchor=anchors.push(row);
      rows.push(row);
      const d=new Date(row.startedAt);
      const day=d.setHours(0,0,0,0);
      add(days,day,row);
      if(row.project)add(projects,row.project,row);
      if(row.kind==='action')actionCount++;
      sessions.add(row.sessionId);
    }
    chunk.remove();
  }
  document.getElementById('atlas-settings').remove();
  rows.sort((a,b)=>a.startedAt-b.startedAt);
  function lower(time){
    let lo=0,hi=rows.length;
    while(lo<hi){
      const m=(lo+hi)>>>1;
      if(rows[m].startedAt<time)lo=m+1;else hi=m;
    }
    return lo;
  }
  let cache={};
  function range(from,to,query){
    if(cache.from===from&&cache.to===to&&cache.q===query)return cache.rows;
    let view=rows.slice(lower(from),lower(to));
    if(query){
      const needle=query.toLowerCase();
      view=view.filter(row=>[row.text,row.originalText,row.summary,row.project,row.speaker,row.kind,row.id,row.sessionId]
        .some(value=>value&&value.toLowerCase().includes(needle))||
        row.topics.some(path=>path.some(s=>s.toLowerCase().includes(needle))));
    }
    cache={from,to,q:query,rows:view};
    return view;
  }
  return Object.freeze({
    rows,range,actionCount,sessionCount:sessions.size,pivot:settings.pivot??rows.at(-1).startedAt,
    days:[...days.values()].sort((a,b)=>b.key-a.key),
    projects:[...projects.values()].sort((a,b)=>b.n-a.n||b.last-a.last),
    anchor:n=>anchors[n-1],
    media:row=>media.get(JSON.stringify([row.sessionId,String(row.part)]))
  });
})();
