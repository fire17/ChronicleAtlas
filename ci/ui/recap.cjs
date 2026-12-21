'use strict';
// Isolate the active session from the map. Real SegmentWorker events can be
// generic "changed" notifications. This fixture uses both event contracts.
const assert=require('node:assert/strict');
const path=require('node:path');
function scenario(){
  const base=Date.UTC(2026,0,1,21,59,54),original=window.AtlasNative.call;
  const rows=[];
  const row=i=>{
    const at=base+(i===12?11:i)*1000,offsetMs=i*1000;
    const tokens=i===11?['מסלול','  חדש','\nלכוכב']:i===12?['Solar',' orbit']:['Draft',' '+i];
    const text=tokens.join('');
    return {sessionId:'new',id:'new@'+i,startedAt:at,endAt:at+900,offsetMs,
      text:i===6?'Edited phrase':i===4?'<img src="bad" onerror="window.injected=true">':text,
      ...(i===6?{revision:1,originalText:text,classification:'human'}:{}),
      ...(i===10?{classification:'rules-v2:prior-text'}:{}),
      speaker:i===11?'unknown':'S001',overlap:i===11,
      kind:i<11?'action':'note',decision:i===9?'accepted':i===8?'rejected':'pending',
      topics:[i>8?['תצפית','אסטרונומיה']:i>=6?['Studio','Sketch']:['תצפית','אסטרונומיה']],
      timing:i===5?'window':i===11?'zipformer-emission-estimate-v1':'whisper-dtw-base-v1',
      words:i===5?[]:tokens.map((token,j)=>({text:token,start_ms:offsetMs+200*j,end_ms:offsetMs+200*(j+1),
         speaker:i===11?'unknown':'S001',attribution:i===11?'overlap':'assigned',overlap_ms:i===11?91:0}))};
  };
  for(let i=0;i<12;i++)rows.unshift(row(i));
  window.recapEvent=(n,type='changed',sessionId='new')=>{
    if(n!==null)rows.unshift(row(n));
    window.atlasEvent(type==='changed'?{type}:{type,sessionId});
  };
  window.AtlasNative.call=raw=>{
    const r=JSON.parse(raw);
    if(r.action==='query'&&r.sessionId==='new'){
      window.calls.push(r);
      const selected=rows.filter(v=>v.startedAt>=r.from&&v.startedAt<r.to&&
        (!r.decision||v.decision===r.decision)&&(!r.kind||v.kind===r.kind));
      const page=selected.slice(r.offset,r.offset+r.limit);
      if(window.invalidRecap)page[0]={...page[0],sessionId:'foreign',text:'PRIVATE_OTHER'};
      return JSON.stringify({ok:true,items:page,more:selected.length>r.limit+r.offset});
    }
    if(r.action==='history'&&r.sessionId==='new'){
      window.calls.push(r);
      return JSON.stringify({ok:true,items:[rows.find(v=>v.id===r.id)]});
    }
    const result=JSON.parse(original(raw));
    if(r.action==='list'){
      const s=JSON.parse(original(JSON.stringify({action:'state'})));
      result.sessions.unshift({id:'new',startedAt:base,endedAt:base+20000,durationMs:18000,bytes:84000,segments:2,
        status:s.id==='new'?s.status:'completed'});
    }
    if(r.action==='state')result.muted=false;
    if(r.action==='engine'){result.state='ready';result.pending=2}
    return JSON.stringify(result);
  };
}
module.exports=async(browser,pageFor,dir)=>{
  const page=await pageFor(browser,360,800,true);
  const loc=s=>page.locator(s);
  const key=a=>loc('dialog [data-act="'+a+'"]');
  const click=a=>key(a).first().click();
  const tab=v=>loc('[data-act="recapTab"][data-value="'+v+'"]').click();
  const scope=()=>page.evaluate(()=>window.calls.filter(r=>r.action==='query'&&r.sessionId==='new'));
  const event=(n,type='changed',session='new')=>page.evaluate(args=>window.recapEvent(...args),[n,type,session]);
  const ordered=()=>loc('#recap-stream article>.original blockquote').allTextContents();
  const screenshot=label=>page.screenshot({path:path.join(dir,'recap-'+label+'.png')});
  const fits=async()=>assert.ok(await page.evaluate(()=>{
    const modal=document.querySelector('dialog'),stream=document.querySelector('#recap-stream');
    const rect=modal.getBoundingClientRect(),btn=document.querySelector('#transport');
    return rect.left>=0&&rect.right<=innerWidth+1&&rect.top>=0&&rect.bottom<=innerHeight+1&&
      stream.clientWidth>=200&&stream.scrollWidth<=stream.clientWidth+1&&
      (!btn||btn.getBoundingClientRect().bottom<innerHeight);
  }),'recap and recorder controls must fit');
  await page.evaluate(scenario);
  await loc('nav [data-act=record]').click();await click('start');await page.waitForSelector('#saved');
  assert.equal(await loc('#recap-toggle').getAttribute('aria-expanded'),'false');
  assert.equal(await loc('#recap').textContent(),'');
  assert.deepEqual(await scope(),[],'hidden panel makes no session queries');
  await click('recapToggle');
  const latest='מסלול  חדש\nלכוכב';
  assert.equal((await ordered())[0],latest);
  assert.equal((await ordered()).length,8);
  assert.equal(await loc('#recap img').count(),0);
  assert.equal(await loc('#recap .source-label').first().textContent(),'תמלול משוער · לא מאומת');
  const firstQueries=await scope();
  assert.deepEqual(firstQueries.map(q=>[q.limit,q.kind,q.decision]),[[8,undefined,undefined],[4,'action','pending']]);
  assert.ok(firstQueries.every(q=>!q.tally&&!q.offset&&q.from===0&&!q.project&&!q.q));
  await fits();await screenshot('live-he');
  await event(12);
  await page.waitForFunction(()=>document.querySelector('#recap-stream article>.original blockquote')?.textContent==='Solar orbit');
  assert.equal((await ordered())[1],latest,'equal wall times sort by audio offset');
  const details=loc('#recap-stream article').nth(1).locator('details');
  await details.locator('summary').click();
  assert.equal(await details.locator('li').count(),3);
  assert.match(await details.textContent(),/זמני המילים בעברית משוערים/);
  assert.match(await details.textContent(),/00:00:11.000.*00:00:11.200.*חפיפה/);
  await event(13,'evidence');
  await page.waitForSelector('#recap-refresh:not([hidden])');
  assert.ok(await details.evaluate(el=>el.open));
  assert.equal((await ordered())[0],'Solar orbit','active inspection freezes replacement');
  await click('pause');await click('resume');
  assert.ok(await details.evaluate(el=>el.open));
  assert.ok(await details.evaluate(el=>{
    const box=el.closest('#recap-stream').getBoundingClientRect(),row=el.querySelector('li').getBoundingClientRect();
    return row.top>=box.top-1&&row.bottom<=box.bottom+1;
  }),'the first timing entry should be visible without scrolling the recorder');
  await fits();await screenshot('timing-he');
  await click('recapRefresh');
  assert.equal((await ordered())[0],'Draft 13');
  await tab('topics');
  assert.equal(await loc('.recap-branch').count(),2);
  await loc('.recap-branch>summary').last().click();
  assert.equal(await loc('.recap-branch[open] .original blockquote').first().textContent(),'Draft 7');
  await tab('actions');
  assert.deepEqual(await ordered(),['Draft 7','Edited phrase','Draft 5'],'exclude stale, rejected and accepted proposals');
  assert.equal(await key('recapReview').count(),0,'keep the recorder controls during capture');
  const actions=loc('#recap-stream article');
  await actions.nth(1).locator('summary').click();
  assert.equal(await actions.nth(1).locator('details blockquote').textContent(),'Draft 6');
  await actions.nth(2).locator('summary').click();
  assert.match(await actions.nth(2).textContent(),/אין תזמון תקין/);
  await click('recapToggle');
  assert.equal(await loc('#recap').textContent(),'');
  const hidden=await scope();
  await event(14);await page.waitForTimeout(310);
  assert.deepEqual(await scope(),hidden);
  await click('recapToggle');assert.equal((await ordered())[0],'Draft 14');
  await page.evaluate(()=>{
    Object.defineProperty(document,'hidden',{configurable:true,value:true});
    document.dispatchEvent(new Event('visibilitychange'));
    delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));
  });
  assert.equal(await loc('#recap').textContent(),'');
  await click('recapToggle');await click('close');
  await loc('nav [data-act=record]').click();
  assert.equal(await loc('#recap-toggle').getAttribute('aria-expanded'),'false');
  await click('stop');
  await page.waitForSelector('.session');
  await loc('[data-act="language"]').click();
  const morning=()=>loc('.session [data-act="recap"][data-id="new"]').click();
  await morning();
  assert.equal((await ordered())[0],'Draft 14');
  await tab('actions');
  assert.equal(await key('recapReview').count(),3);
  assert.match(await loc('#recap-stream').textContent(),/1 Jan/,'includes candidates from before midnight');
  await fits();await screenshot('morning-en');
  await click('recapReview');
  assert.equal(await loc('#review-text').inputValue(),'Draft 7');
  await loc('dialog .dialog-head [data-act=close]').click();
  await page.evaluate(()=>window.invalidRecap=true);
  await morning();
  assert.equal(await loc('#recap article').count(),0,'reject a foreign session reply');
  assert.ok(!(await loc('#recap').textContent()).includes('PRIVATE_OTHER'));
  await page.evaluate(()=>window.invalidRecap=false);
  await click('recapRefresh');
  await page.setViewportSize({width:320,height:672});
  await fits();await click('recapSource');
  assert.equal(await loc('.source-target blockquote').first().textContent(),'Draft 14');
  assert.ok(await page.evaluate(()=>!window.calls.some(r=>['installReview','installEngine','review','process','play','export'].includes(r.action))));
  await page.close();
  console.log('Bounded recording recap and live word timing passed with cross-midnight, privacy and stale update checks.');
  await captions(browser,pageFor,dir);
};

async function captions(browser,pageFor,dir){
  const page=await pageFor(browser,360,800,true);
  await page.evaluate(scenario);
  await page.evaluate(()=>{
    const original=window.AtlasNative.call;
    const settings={hebrewState:'ready',hebrewEnabled:true};
    window.captionOptions=patch=>{Object.assign(settings,patch);window.atlasEvent({type:'engine'})};
    window.blockCurrentRun=()=>{window.waitForResume=true;window.atlasEvent({type:'changed'})};
    window.captionCalls=[];
    window.captionReply={ok:true,text:'',interrupted:false};
    window.AtlasNative.call=raw=>{
      const r=JSON.parse(raw);
      if(r.action==='caption'){
        window.captionCalls.push({...r,at:performance.now()});
        return JSON.stringify(r.active?window.captionReply:{ok:true});
      }
      if(r.action==='engine')return JSON.stringify({...JSON.parse(original(raw)),...settings});
      if(r.action==='resume')window.waitForResume=false;
      if(r.action==='state'&&window.waitForResume){
        const state=JSON.parse(original(raw));
        return JSON.stringify({...state,analysisWaitingForResume:state.status==='recording'});
      }
      return original(raw);
    };
  });
  const set=patch=>page.evaluate(p=>window.captionOptions(p),patch);
  const reply=(text,interrupted=false)=>page.evaluate(p=>window.captionReply={ok:true,...p},{text,interrupted});
  const calls=()=>page.evaluate(()=>window.captionCalls);
  const el=s=>page.locator(s);
  const click=a=>el('dialog [data-act="'+a+'"]').first().click();
  const tab=t=>el('dialog [data-act="recapTab"][data-value="'+t+'"]').click();
  const enter=()=>el('nav [data-act=record]').click();
  const show=()=>click('recapToggle');
  const open=async()=>{
    assert.equal(await el('#live-caption').count(),1);
    assert.equal((await calls()).at(-1).active,true);
  };
  const release=async action=>{
    const stopped=()=>calls().then(all=>all.filter(r=>!r.active).length);
    const before=await stopped();
    await action();
    assert.equal(await el('#live-caption').count(),0);
    assert.equal(await stopped(),before+1,'release exactly once');
    assert.equal((await calls()).at(-1).active,false);
  };
  const quiet=async()=>{
    const count=(await calls()).length;
    await page.waitForTimeout(650);
    assert.equal((await calls()).length,count,'no heartbeat');
  };
  const top=()=>el('#recap-stream').evaluate(node=>node.getBoundingClientRect().top);
  await enter();await click('start');await page.waitForSelector('#saved');
  await show();await quiet();
  await set({captionAvailable:true,hebrewEnabled:false});await quiet();
  await show();await set({hebrewEnabled:true});await quiet();
  assert.deepEqual(await calls(),[],'unavailable, disabled or collapsed');
  const injected='<img src="bad" onerror="window.leaked=1"> DRAFT_ONLY';
  await reply(injected);await show();await open();
  await page.waitForFunction(()=>window.captionCalls.length>=3);
  const observed=await calls();
  assert.ok(observed.slice(1).every((r,i)=>r.at-observed[i].at>=430),'no polling from meter updates');
  assert.equal(await el('.caption-text').textContent(),injected);
  assert.equal(await el('#live-caption img').count(),0);
  assert.match(await el('#caption-heading').textContent(),/טיוטה.*לא מאומתת.*לא נשמרת/);
  assert.ok(!((await el('#recap-stream').textContent()).includes('DRAFT_ONLY')));
  const y=await top();
  await reply('',true);
  await page.waitForFunction(()=>document.querySelector('.caption-text')?.textContent.includes('הטיוטה נקטעה'));
  assert.ok(!(await el('.caption-text').textContent()).includes('DRAFT_ONLY'));
  assert.equal(await top(),y);
  await reply('מילה '.repeat(150)+'תצפית בחלל',true);
  await page.waitForFunction(()=>document.querySelector('.caption-text')?.textContent.endsWith('תצפית בחלל'));
  await page.waitForSelector('#live-caption .caption-gap:visible');
  assert.ok((await el('.caption-text').textContent()).endsWith('תצפית בחלל'));
  assert.equal(await top(),y,'draft size and interruptions do not move saved excerpts');
  await page.evaluate(()=>window.recapEvent(12));
  await page.waitForFunction(()=>document.querySelector('#recap-stream article>.original blockquote')?.textContent==='Solar orbit');
  assert.ok((await calls()).every(r=>r.active),'sealed evidence refresh preserves the same caption');
  await reply('הכוכב נראה מעל האופק',false);
  await page.waitForFunction(()=>document.querySelector('.caption-text')?.textContent==='הכוכב נראה מעל האופק');
  await page.screenshot({path:path.join(dir,'draft-caption-he.png')});
  // A grant obtained after the run started cannot enable temporary speech
  // recognition for this run. Previously saved excerpts remain reachable.
  await release(()=>page.evaluate(()=>window.blockCurrentRun()));
  assert.ok(!(await el('dialog').textContent()).includes('הכוכב נראה מעל האופק'));
  assert.match(await el('#queue').textContent(),/השהו והמשיכו.*טיוטה חיה/);
  await show();
  assert.equal(await el('#recap-toggle').textContent(),'הצגת טקסט שמור');
  await show();await quiet();
  assert.equal(await el('#live-caption').count(),0);
  assert.equal(await el('#recap-stream article').count(),8);
  await click('pause');await quiet();
  await reply('אור חדש');await click('resume');await open();
  assert.equal(await el('.caption-text').textContent(),'אור חדש');
  await release(()=>tab('topics'));await tab('actions');await quiet();
  await tab('words');await open();
  await release(()=>click('pause'));await quiet();await click('resume');await open();
  await release(()=>set({captionAvailable:false}));await quiet();await set({captionAvailable:true});await open();
  await release(()=>set({hebrewEnabled:false}));await set({hebrewEnabled:true});await open();
  await release(show);await quiet();await show();await open();
  await release(()=>page.evaluate(()=>{
    Object.defineProperty(document,'hidden',{configurable:true,value:true});
    document.dispatchEvent(new Event('visibilitychange'));
    delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));
  }));
  await quiet();
  assert.equal(await el('#recap').textContent(),'');
  await show();await release(()=>click('close'));
  await el('#header [data-act=language]').click();
  await page.setViewportSize({width:320,height:675});
  await reply('The camera is pointed east.',true);
  await enter();await show();await open();
  assert.match(await el('#caption-heading').textContent(),/Live draft.*unverified.*not saved/);
  assert.ok(await el('dialog').evaluate(d=>d.scrollWidth<=d.clientWidth+1));
  assert.ok(await el('#transport').evaluate(d=>d.getBoundingClientRect().bottom<innerHeight));
  await page.screenshot({path:path.join(dir,'draft-caption-en.png')});
  await release(()=>page.evaluate(()=>window.blockCurrentRun()));
  await show();await quiet();
  assert.equal(await el('#recap-toggle').textContent(),'Show saved text');
  assert.match(await el('#queue').textContent(),/Pause and resume.*Words is open/);
  await click('pause');await click('resume');await quiet();
  assert.equal(await el('#recap-toggle').textContent(),'Show live text');
  await show();await open();
  await reply('',true);
  await page.waitForFunction(()=>document.querySelector('.caption-text')?.textContent.includes('Hide and reopen text to retry'));
  assert.ok(await el('.caption-text').evaluate(n=>n.scrollHeight<=n.clientHeight+1),'retry hint fits two lines');
  await page.screenshot({path:path.join(dir,'draft-interrupted-en.png')});
  await release(async()=>{
    await page.evaluate(()=>window.captionReply={ok:false,error:'DO_NOT_SHOW'});
    await page.waitForSelector('#live-caption',{state:'detached'});
  });
  await quiet();
  assert.ok(!(await el('dialog').textContent()).includes('DO_NOT_SHOW'));
  await reply('New prompt');await tab('topics');await tab('words');await open();
  await release(()=>click('stop'));await page.waitForSelector('.session');
  await el('.session [data-act="recap"][data-id="new"]').click();await quiet();
  assert.equal(await el('#live-caption').count(),0,'no archived captions');
  assert.ok((await calls()).every(r=>r.id==='new'&&typeof r.active==='boolean'&&Object.keys(r).length===4));
  assert.equal(await page.evaluate(()=>window.leaked||JSON.stringify([localStorage,sessionStorage,window.calls]).includes('DRAFT_ONLY')),false);
  await page.close();
  console.log('Temporary draft captions passed availability, privacy, cadence, scrolling, interruption and release checks.');
}
