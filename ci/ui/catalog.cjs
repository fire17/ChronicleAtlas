'use strict';
// A synthetic versioned host. The shared bridge tests continue to use legacy list{}.
const assert=require('node:assert/strict');
function simulateCatalog(){
  const original=window.AtlasNative.call,base=Date.UTC(2026,5,18,9);
  const entry=i=>({id:'s'+i,startedAt:base+i*2000,durationMs:1000,bytes:4000,segments:1,status:'completed'});
  let revision='process:a',replies=[];
  window.catalogCalls=[];
  window.catalogEvent=(...next)=>{
    replies.push(...next);
    window.atlasEvent({type:'changed'});
  };
  window.AtlasNative.call=raw=>{
    const request=JSON.parse(raw);
    if(request.action!=='list')return original(raw);
    window.catalogCalls.push(request);
    const step=replies.shift();
    if(step==='changes'){
      revision='process:b';
      return JSON.stringify({ok:true,revision,changes:[entry(1001),{...entry(15),durationMs:523000},entry(1000)],removed:['s13']});
    }
    if(step==='invalid')return JSON.stringify({ok:true,revision:'ignored',changes:[entry(1111)],removed:['s1111']});
    if(step==='restart'){
      revision='other:1';
      return JSON.stringify({ok:true,revision,sessions:[entry(48),entry(97)]});
    }
    if(step==='legacy')return JSON.stringify({ok:true,sessions:[entry(12)]});
    if(request.refresh){
      revision='other:2';
      return JSON.stringify({ok:true,revision,sessions:[entry(51)]});
    }
    if(!request.since)return JSON.stringify({ok:true,revision,sessions:Array.from({length:1000},(_,i)=>entry(i))});
    return JSON.stringify({ok:true,revision,unchanged:true});
  };
}
module.exports=async(browser,pageFor)=>{
  const page=await pageFor(browser,360,800,true);
  await page.evaluate(simulateCatalog);
  const loc=s=>page.locator(s);
  const event=(...replies)=>page.evaluate(args=>window.catalogEvent(...args),replies);
  const calls=()=>page.evaluate(()=>window.catalogCalls);
  const first=n=>loc('[data-session]').evaluateAll((els,count)=>els.slice(0,count).map(e=>e.dataset.session),n);
  await loc('nav [data-act="library"]').click();
  assert.equal(await loc('.session').count(),1000);
  assert.deepEqual(await first(3),['s999','s998','s997']);
  await page.evaluate(()=>{
    window.kept=document.querySelector('[data-session="s999"]');
    window.kept.querySelector('[data-act="recap"]').focus();
  });
  await event();await event();await event('changes');
  assert.deepEqual(await calls(),[{action:'list'},...Array.from({length:3},()=>({action:'list',since:'process:a'}))]);
  assert.deepEqual(await first(4),['s1001','s1000','s999','s998']);
  assert.equal(await loc('.session').count(),1001);
  assert.equal(await loc('[data-session="s13"]').count(),0);
  assert.match(await loc('[data-session="s15"]').textContent(),/00:08:43/);
  assert.ok(await page.evaluate(()=>window.kept.isConnected&&window.kept.contains(document.activeElement)));
  await event('invalid');
  assert.deepEqual((await calls()).slice(-2),[{action:'list',since:'process:b'},{action:'list'}]);
  assert.equal(await loc('.session').count(),1000);
  assert.equal(await loc('[data-session="s1111"]').count(),0);
  await event('restart');
  assert.deepEqual(await first(3),['s97','s48']);
  await loc('[data-act=refreshLibrary]').click();
  assert.deepEqual((await calls()).at(-1),{action:'list',refresh:true});
  assert.deepEqual(await first(3),['s51']);
  await event('legacy');
  assert.deepEqual((await calls()).at(-1),{action:'list',since:'other:2'});
  assert.equal(await loc('[data-act=refreshLibrary]').count(),0);
  await event();
  assert.deepEqual((await calls()).at(-1),{action:'list'});
  await page.close();
  console.log('Catalog checks passed for 1,000 generated sessions, opaque revisions, delta updates, restart and legacy fallback.');
};
