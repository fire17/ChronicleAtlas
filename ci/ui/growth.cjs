'use strict';
// Reversible map navigation against bundled fictional data and generated edge cases.
const {strict:assert}=require('node:assert');
const path=require('node:path');

module.exports=async function growth(browser,pageFor,dir){
  const page=await pageFor(browser,1440,1080);
  const locator=css=>page.locator(css);
  const click=act=>locator('[data-act="'+act+'"]').first().click();
  const range=locator('#replay-range');
  const scale=()=>locator('.scale.active').getAttribute('data-value');
  const shot=name=>page.screenshot({path:path.join(dir,'growth-'+name+'.png')});
  const checked=await page.evaluate(()=>{
    const rows=[
      {startedAt:8,topics:[['A','a']]},
      {startedAt:10,topics:[['A','a'],['A','a'],['A','b'],['B']]},
      {startedAt:10,topics:[['A','a']]},
      {startedAt:16,topics:[['B'],['A','a']]},
      {startedAt:19,topics:[['C']]},
      {startedAt:21,topics:[['A','a']]}
    ];
    const model=new AtlasTopicHistory(rows,[],[['A',5],['B',2],['C',1]],()=>[['a'],['b']],10,10,21);
    const rare=Array.from({length:16},(_,i)=>({startedAt:100+i,topics:[[String(i)]]}));
    const limited=new AtlasTopicHistory(rare,[],rare.map(r=>[r.topics[0][0]]).reverse(),()=>[],100,100,115);
    return {active:model.active(3),edges:[model.edge(0,1,3),model.edge(0,1,6)],sub:model.children(0,3),
      earlier:model.lanes[0].before,start:model.time(0,10,'first'),last:model.time(0,10,'last'),
      next:model.time(0,10,'next'),prev:model.time(0,16,'prev'),near:model.time(0,17,'near'),
      cap:limited.lanes.length,rare:limited.active(1)[0][0],total:limited.total(16)};
  });
  assert.deepEqual(checked,{active:[['A',3,0],['B',1,1]],edges:[1,2],sub:[['a',3],['b',1]],
    earlier:1,start:10,last:21,next:16,prev:10,near:16,cap:6,rare:'0',total:16});
  await click('language');await click('replay');
  const garden=locator('.history-row').filter({hasText:'Garden'});
  const track=garden.locator('.history-track');
  const node=locator('.node[aria-label^="Garden"]');
  const location=await node.getAttribute('transform');
  assert.equal(await locator('#bars').count(),0);
  assert.equal(await locator('.node[aria-label^="Studio"]').count(),0);
  assert.equal(await locator('.history-name').filter({hasText:'Studio'}).count(),0,'future topic name hidden');
  assert.equal(await garden.getAttribute('data-current'),'1');
  assert.equal(await locator('#summary-text').textContent(),'Pots moved into shade');
  await range.press('Space');
  assert.equal(await locator('#play-replay').getAttribute('aria-label'),'Pause replay');
  await track.focus();
  assert.equal(await locator('#play-replay').getAttribute('aria-label'),'Play replay','pause before replacing a focused topic');
  await click('summaryInspect');
  assert.equal(await locator('dialog .inspect-summary p').textContent(),'Pots moved into shade');
  await locator('dialog .dialog-head [data-act="close"]').click();
  await range.press('End');
  assert.equal(await node.getAttribute('transform'),location,'Garden kept its position');
  assert.equal(await garden.getAttribute('data-current'),'4');
  assert.equal(await locator('.total').textContent(),'20');
  assert.equal(await locator('.relation .orb').count(),1);
  await page.evaluate(()=>scrollTo(0,0));await shot('desktop-en');
  await track.press('Home');
  assert.equal(await locator('.total').textContent(),'1');
  await track.press('ArrowRight');
  assert.equal(await locator('.total').textContent(),'2');
  await track.press('End');
  assert.match(await locator('#preview-text').textContent(),/هل تحتاج/);
  await track.press('ArrowLeft');
  assert.match(await locator('#preview-text').textContent(),/פרחים/);
  await track.click({position:{x:2,y:14}});
  assert.equal(await locator('.total').textContent(),'1');
  await click('cumulative');
  assert.ok(Number(await garden.getAttribute('data-earlier'))>0);
  assert.equal(await garden.getAttribute('data-current'),'1');
  assert.match(await locator('.history-head').textContent(),/earlier/);
  await click('cumulative');
  await range.press('-');
  assert.equal(await scale(),'3');
  assert.match(await locator('.date').textContent(),/15 Jun.*21 Jun/);
  await range.press('-');assert.equal(await scale(),'4');
  await range.press('-');assert.equal(await scale(),'5');
  await range.press('=');await range.press('=');await range.press('=');
  assert.equal(await scale(),'2');
  await range.press('End');
  await garden.locator('.history-name').click();
  assert.match(await locator('.crumbs').textContent(),/Garden/);
  assert.match(await locator('#topic-history').textContent(),/Irrigation/);
  await click('rootTopic');
  await click('language');
  for(const width of [768,390,320]){
    await page.setViewportSize({width,height:926});
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),true,'replay overflow '+width);
    if(width<600){
      const inside=await locator('.replay-controls').evaluate(group=>{
        const area=group.getBoundingClientRect();
        return [...group.querySelectorAll('button')].every(button=>{
          const box=button.getBoundingClientRect();
          return box.left>=area.left-1&&box.right<=area.right+1&&box.height>=40&&
            box.width>=(innerWidth>=390||button.id==='play-replay'?44:32)&&button.scrollWidth<=button.clientWidth+1;
        });
      });
      assert.equal(inside,true,'replay control clipping at '+width);
    }
    if(width===390){await page.evaluate(()=>scrollTo(0,0));await shot('mobile-he')}
  }
  await click('endReplay');
  assert.equal(await locator('#bars').count(),1);
  assert.equal(await locator('#dial').count(),1);
  await locator('[data-act="scale"][data-value="3"]').click();
  assert.equal(await locator('.dial-value').textContent(),'25');
  await click('calendar');await page.fill('#date','2027-01-01');await locator('#picker button').click();
  assert.equal(await locator('.dial-value').textContent(),'53');
  assert.match(await locator('.dial-sub').textContent(),/2026/);
  await click('next');assert.equal(await locator('.dial-value').textContent(),'01');
  assert.match(await locator('.dial-sub').textContent(),/2027/);
  await page.close();
  console.log('Topic growth checks passed for stable layout, source and summary separation, week boundaries, temporal edges and reversible seeking.');
};
