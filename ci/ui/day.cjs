'use strict';
// Exercise a single topic across dates and distinguish evidence verification
// from accepting a suggested decision. Inputs are fictional.
const assert=require('node:assert/strict');
module.exports=async(browser,pageFor,dir)=>{
  const page=await pageFor(browser,390,844);
  const el=s=>page.locator(s),act=k=>el('[data-act="'+k+'"]').first();
  const click=k=>act(k).click();
  const pick=i=>el('.scale[data-value="'+i+'"]').click();
  const label=()=>act('calendar').textContent();
  const inside=async selector=>{
    const measurements=await el(selector).evaluate(item=>{
      const frame=item.parentElement.getBoundingClientRect(),box=item.getBoundingClientRect();
      return {overflow:item.parentElement.scrollWidth>frame.width+2,
        visible:box.left>=frame.left-1&&box.right<=frame.right+1&&box.left>=0&&box.right<=innerWidth};
    });
    assert.deepEqual(measurements,{overflow:true,visible:true},selector+' fully visible within horizontal strip');
  };
  const count=async(mode,n)=>assert.equal(await el('.daily-stat.'+mode+' bdi').textContent(),String(n));
  for(const lang of ['he','en']){
    const en=lang==='en';
    const studio=en?'Studio':'סטודיו',branch=en?'Production':'הפקה';
    await el('.root-node[aria-label^="'+studio+'"]').click();
    await el('.root-node[aria-label^="'+branch+'"]').click();
    assert.equal(await el('.total').textContent(),'3');
    await click('daily');
    assert.ok((await el('.day-scope').textContent()).includes(studio+' / '+branch));
    await count('pending',1);await count('accepted',2);
    assert.equal(await el('.excerpt').count(),1);
    assert.equal(await el('.excerpt .original').getAttribute('data-wording'),'draft');
    assert.equal(await el('.excerpt .original blockquote').textContent(),'רגע, איזו גרסה?');
    await el('.daily-stat.accepted').click();
    await el('[data-act=kind][data-value=decision]').click();
    await inside('.filter-choices [data-act=kind].active');
    assert.equal(await el('.excerpt').count(),1);
    assert.equal(await el('.day-kind bdi').textContent(),'1 / 2');
    assert.match(await el('.revision-tools .tag').textContent(),en?/Accepted proposal/:/הצעה אושרה/);
    assert.equal(await el('.original').getAttribute('data-wording'),'fictional','never claim a demo is device-confirmed');
    await page.evaluate(()=>scrollTo(0,0));
    await page.screenshot({path:dir+'/day-branch-'+lang+'.png'});
    await click('clearKind');assert.equal(await el('.excerpt').count(),2);
    await click('prev');assert.match(await label(),/17/);
    assert.ok((await el('.day-scope').textContent()).includes(branch),'keep branch on a day without matching items');
    await click('next');await count('accepted',2);
    await click('calendar');assert.equal(await el('#picker #time').count(),0);
    await el('#picker button').click();
    await click('rootTopic');
    await count('pending',17);await count('accepted',2);
    await el('nav [data-act=map]').click();
    await click('today');
    // Changing the clock from the day view must actually narrow the content.
    await click('calendar');
    await el('#time').fill('07:45');
    assert.equal(await el('#picker-scale').inputValue(),'0');
    await el('#picker button').click();
    assert.match(await label(),/07:45/);assert.equal(await el('.total').textContent(),'1');
    await click('calendar');await el('#time').fill('09:04');
    await el('#picker-scale').selectOption('1');
    await el('#picker button').click();
    assert.match(await label(),/09:00/);
    await pick(2);
    if(!en)await click('language');
  }
  const gap=await page.evaluate(()=>{
    for(let day=1;day<=31;day++)if(new Date(2026,2,day,2,30).getHours()!==2)return '2026-03-'+String(day).padStart(2,'0');
  });
  if(gap){
    await click('calendar');await el('#date').fill(gap);await el('#time').fill('02:30');
    await el('#picker button').click();
    assert.match(await el('dialog .modal-status').textContent(),/does not exist/);
    await el('dialog .dialog-head [data-act=close]').click();
  }
  const cancelDial=async total=>{
    await page.evaluate(()=>scrollTo(0,0));
    await el('#dial').evaluate(e=>e.addEventListener('pointerdown',p=>window.gesture=p.pointerId,{once:true}));
    const box=await el('#dial').boundingBox(),at=await label();
    await page.mouse.move(box.x+box.width*.5,box.y+box.height*.12);
    await page.mouse.down();
    await page.mouse.move(box.x+box.width*.88,box.y+box.height*.5,{steps:6});
    await page.waitForFunction(name=>document.querySelector('.date').textContent!==name,at);
    await page.evaluate(()=>document.querySelector('#dial').dispatchEvent(new PointerEvent('pointercancel',{pointerId:window.gesture,bubbles:true})));
    await page.mouse.up();
    assert.equal(await label(),at);
    assert.equal(await el('.total').textContent(),String(total));
  };
  await click('today');await cancelDial(20);
  // Six levels exceed a small screen in both directions. Deep links must
  // reveal the selected label and cancelled gestures must preserve page 2.
  await page.setViewportSize({width:320,height:844});
  const branch=['Community garden','Neighborhood exchange','תכנון לפי עונות','חלוקה לקבוצות קטנות','Evening tasks','תורנות השקיה בקיץ'];
  const lines=Array.from({length:105},(_,i)=>JSON.stringify({id:'demo-'+i,sessionId:'fixture',
    text:'Generated sample '+i,speaker:'S001',startedAt:Date.UTC(2026,5,18,8,0,i),topics:[branch],kind:'decision'}));
  await el('nav [data-act="library"]').click();
  const choose=page.waitForEvent('filechooser');await click('import');
  await (await choose).setFiles({name:'sample.jsonl',mimeType:'application/jsonl',buffer:Buffer.from(lines.join('\n'))});
  await page.waitForSelector('.source.file');
  await el('.excerpt .tags [data-act=branch]').first().click();
  for(const lang of ['en','he']){
    if(lang==='he')await click('language');
    await inside('.crumbs .last');
    assert.equal(await el('.crumbs .last').textContent(),branch.at(-1));
    assert.equal(await el('.crumbs .last').getAttribute('aria-label'),branch.at(-1));
    assert.equal(await el('.crumbs [aria-current=location]').count(),1);
    await click('older');
    assert.deepEqual(await el('.paging bdi').allTextContents(),['101–105','101–105']);
    await cancelDial(105);
    assert.deepEqual(await el('.paging bdi').allTextContents(),['101–105','101–105']);
    await inside('.crumbs .last');
    await page.screenshot({path:dir+'/deep-branch-'+lang+'.png'});
    await el('.chart-foot .leaf-source').press('Enter');
    assert.ok(await el('#readings h2').evaluate(e=>e===document.activeElement));
  }
  await page.close();
  console.log('Day, nested topic, visible category totals, picker precision, source marks and cancelled dial checks passed.');
};
