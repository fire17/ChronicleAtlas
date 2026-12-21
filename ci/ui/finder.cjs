'use strict';
// Synthetic, two dates and two recordings. A rare term occurs only after
// 4,096 rows. The chosen source shares its timestamp with 131 other rows.
const assert=require('node:assert/strict');
function fixture(){
  const original=window.AtlasNative.call,midnight=Date.UTC(2026,0,1,22);
  const sessions=[
    {id:'a',startedAt:midnight-200000,durationMs:180000},
    {id:'b',startedAt:midnight-420000,durationMs:7800000}
  ].map(r=>({...r,bytes:75634,segments:9,status:'completed'}));
  const base={revision:0,kind:'note',speaker:'S001',verified:false};
  const rows=Array.from({length:5000},(_,i)=>{
    const at=midnight+5000+(i<132?0:i*1000);
    return {...base,id:'b@'+i,sessionId:'b',startedAt:at,endAt:at+200,offsetMs:12345+i*230,
      text:i?'Sample '+i:'אור Needle <img src=x> סוף',topics:i?[['Workshop']]:[['Work','Sky']]};
  }).reverse();
  rows.push({...base,id:'a@0',sessionId:'a',startedAt:midnight-30000,endAt:midnight-29500,offsetMs:156000,
    text:'Needle הסוף Stale_only',topics:[['Work','Tide']],verified:true});
  const removed=new Set();
  window.findCalls=[];
  window.erase=id=>removed.add(id);
  window.resetArchive=()=>removed.clear();
  const key=r=>[r.startedAt,r.sessionId,r.offsetMs];
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const matches=(r,p)=>!p.topic||r.topics.some(path=>p.topic.every((label,j)=>path[j]===label));
  let waiting=false;
  window.AtlasNative.call=raw=>{
    const p=JSON.parse(raw);
    if(p.action==='installEngine')waiting=true;
    if(p.action==='state')return JSON.stringify({...JSON.parse(original(raw)),analysisWaitingForResume:waiting});
    if(p.action==='list')return JSON.stringify({ok:true,sessions:sessions.filter(s=>!removed.has(s.id))});
    if(p.action==='archiveSearch'){
      window.findCalls.push(p);
      if(p.mode==='resolve')return JSON.stringify({ok:true,valid:rows.some(row=>!removed.has(row.sessionId)&&
        row.id===p.id&&same(key(row),key(p))&&row.revision===p.revision)});
      if(p.mode==='topics')return JSON.stringify(p.after?{ok:true,paths:[['Work','Sky'],['Work','Tide']],more:false}:
        {ok:true,paths:[],more:true,next:{path:['Work','Sky'],sessionId:'obsolete'}});
      if(p.mode!=='hits'||'tally' in p||p.limit<1||p.limit>20)throw Error('unbounded request');
      if(window.badReply)return JSON.stringify({ok:true,items:[],scanned:0,more:true,next:p.after});
      if(window.stopSoon){
        window.stopSoon=false;
        requestAnimationFrame(()=>document.querySelector('[data-find=stop]')?.click());
      }
      const list=rows.filter(r=>r.startedAt>=p.from&&r.startedAt<p.to&&!removed.has(r.sessionId));
      const start=p.after?list.findIndex(r=>same(key(r),p.after))+1:0;
      const items=[];
      let i=start;
      while(i<list.length&&i-start<256&&items.length<p.limit){
        const r=list[i++],match=r.text.toLowerCase().indexOf(p.q.toLowerCase());
        if(match<0||!matches(r,p))continue;
        const {id,sessionId,startedAt,offsetMs,revision,verified}=r;
        items.push({id,sessionId,startedAt,offsetMs,revision,verified,snippet:r.text,match,path:r.topics[0]});
      }
      return JSON.stringify({ok:true,items,scanned:i-start,more:i<list.length,next:i<list.length?key(list[i-1]):undefined});
    }
    if(p.action==='query'&&p.sessionId==='b'){
      const subset=rows.filter(r=>!removed.has('b')&&r.sessionId==='b'&&r.startedAt>=p.from&&r.startedAt<p.to);
      return JSON.stringify({ok:true,matchedCount:subset.length,items:subset.slice(p.offset,p.offset+p.limit),more:subset.length>p.offset+p.limit});
    }
    return original(raw);
  };
}
module.exports=async(browser,pageFor,dir)=>{
  const page=await pageFor(browser,360,785,true);
  const loc=s=>page.locator(s);
  const find=k=>loc('[data-find="'+k+'"]').first().click();
  const act=k=>loc('[data-act="'+k+'"]').first().click();
  const wait=s=>page.waitForSelector(s);
  const hits=()=>loc('.find-hit').count();
  const calls=()=>page.evaluate(()=>window.findCalls.filter(c=>c.mode==='hits'));
  const run=async q=>{await loc('#find-text').fill(q);await loc('#find-text').press('Enter')};
  const status=async word=>page.waitForFunction(s=>document.querySelector('#find-state')?.textContent.includes(s),word);
  const fits=async()=>assert.ok(await loc('dialog').evaluate(el=>el.scrollWidth<=el.clientWidth+1));
  const close=()=>loc('.dialog-head [data-act=close]').click();
  assert.ok(await page.evaluate(()=>!window.calls.some(r=>r.action==='archiveSearch')),'no startup search');
  await page.evaluate(fixture);
  await loc('nav [data-act=library]').click();
  await act('findArchive');
  assert.equal((await calls()).length,0);
  await run('needle');
  await status('נותרו');
  assert.equal((await calls()).length,16);
  assert.equal(await hits(),0);
  assert.match(await loc('#find-state').textContent(),/עדיין לא.*4096/);
  await find('next');await status('החיפוש הושלם');
  assert.equal(await hits(),2);
  assert.equal(await loc('#find-results h3').count(),2);
  assert.equal(await loc('#find-results img').count(),0);
  assert.deepEqual(await loc('.find-hit mark').allTextContents(),['Needle','Needle']);
  assert.match(await loc('.find-hit').first().textContent(),/00:00:05.*00:00:12\.345.*תמלול משוער/);
  assert.match(await loc('.find-hit').last().textContent(),/תמליל מאומת/);
  await fits();await page.screenshot({path:dir+'/find-recordings-he.png'});
  await loc('.find-hit').first().press('Enter');
  await wait('.source-target');
  assert.equal(await loc('.source-target blockquote').first().textContent(),'אור Needle <img src=x> סוף');
  await loc('.source-target [data-act=listen]').click();
  assert.ok(await page.evaluate(()=>window.calls.some(c=>c.action==='play'&&c.id==='b'&&c.offsetMs===12345)));
  await close();
  await act('returnFind');
  await status('החיפוש הושלם');
  assert.equal(await hits(),2);
  assert.ok(await loc('.find-hit').first().evaluate(b=>b===document.activeElement));
  await find('prev');await status('נותרו');
  assert.equal(await hits(),0);
  await find('next');await status('החיפוש הושלם');
  await page.evaluate(()=>window.erase('a'));
  await loc('.find-hit').last().click();
  await status('הוסר');
  assert.equal(await hits(),0,'recheck removes a stale selection without opening cached wording');
  assert.ok(!(await loc('dialog').textContent()).includes('Stale_only'));
  await close();await loc('#header [data-act=language]').click();
  await page.evaluate(()=>window.resetArchive());
  await loc('nav [data-act=library]').click();
  await loc('#header [data-act=search]').click();
  await page.setViewportSize({width:320,height:720});
  await loc('#find-day').focus();
  assert.ok(await loc('#find-day').evaluate(el=>document.activeElement===el&&getComputedStyle(el).opacity==='1'&&el.getBoundingClientRect().height>=44),
    'keyboard users can see the actual date segments');
  await loc('#find-day').fill('2026-01-01');
  assert.equal(await loc('#find-day').inputValue(),'2026-01-01');
  await fits();
  await run('');await status('Search complete');
  assert.equal(await hits(),1,'local date includes the previous evening only');
  const day=(await calls()).at(-1);
  assert.equal(day.to,Date.UTC(2026,0,1,22));
  await find('all');await status('Earlier excerpts remain');
  assert.equal(await loc('[data-find=all]').getAttribute('aria-pressed'),'true');
  assert.equal(await loc('#find-results').getAttribute('aria-busy'),'false');
  assert.equal(await hits(),20);
  await find('topics');await find('next-topics');
  await fits();await page.screenshot({path:dir+'/find-topics-en.png'});
  await loc('[data-find=path][data-level="0"]').first().click();
  await status('Earlier excerpts remain');
  await find('next');await status('Search complete');
  assert.equal(await hits(),2,'parent matches children but not Workshop');
  assert.deepEqual((await calls()).at(-1).topic,['Work']);
  await fits();
  await loc('.find-hit').first().click();await wait('.source-target');
  await page.evaluate(()=>window.atlasBack());
  await status('Search complete');
  assert.equal(await hits(),2);
  await find('reset');
  await page.evaluate(()=>window.stopSoon=true);
  await run('absent');await status('Search stopped');
  assert.equal(await loc('#find-results').getAttribute('aria-busy'),'false');
  const count=(await calls()).length;
  await page.evaluate(()=>new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve))));
  assert.equal((await calls()).length,count,'stop cancels the pending scan');
  await find('resume');await status('Earlier excerpts remain');
  await find('next');await status('Search complete');
  assert.equal(await hits(),0);
  await run('Stale_only');await status('Earlier excerpts remain');
  await page.evaluate(()=>window.erase('a'));
  await find('next');await status('Search complete');
  assert.equal(await hits(),0,'later pages never prefetch now-deleted text');
  await page.evaluate(()=>window.badReply=true);
  await run('absent');await status('could not finish');
  await page.evaluate(()=>{window.badReply=false;window.resetArchive()});
  await run('Sample');await status('Earlier excerpts remain');
  await page.evaluate(()=>{
    Object.defineProperty(document,'hidden',{configurable:true,value:true});
    document.dispatchEvent(new Event('visibilitychange'));
    delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));
  });
  assert.equal(await loc('#find-form').count(),0);
  assert.ok(await page.evaluate(()=>!JSON.stringify([localStorage,sessionStorage]).includes('needle')));
  await loc('nav [data-act=transcript]').click();await loc('#header [data-act=search]').click();
  await loc('#search-input').fill('Needle');await loc('dialog [data-act=findArchive]').click();
  assert.equal(await loc('#find-text').inputValue(),'Needle');
  await close();
  // A newly granted engine does not retroactively cover an in-progress run.
  await loc('nav [data-act=record]').click();
  await act('start');await wait('#saved');await close();
  await loc('nav [data-act=prefs]').click();await act('install');
  assert.match(await loc('dialog').textContent(),/Pause and resume.*Process earlier audio/);
  await act('installEngine');
  assert.match(await loc('#engine').textContent(),/Pause and resume/);
  await loc('nav [data-act=record]').click();
  assert.match(await loc('#queue').textContent(),/Pause and resume/);
  await page.close();
  console.log('Archive finder passed 5,001 excerpts, local dates, topic prefixes, cancellation, deletion, exact playback and consent.');
};
