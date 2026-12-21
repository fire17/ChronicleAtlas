'use strict';
// The selected topic occurs only in a row outside both the 12-row replay
// preview and the first 100-row transcript page. 130 rows share one timestamp.
const assert=require('node:assert/strict');
const path=require('node:path');

function fixture(replaced=false){
  const start=Date.UTC(2026,5,18,6,0);
  return Array.from({length:132},(_,i)=>{
    const chosen=i===1,at=start+(i===0?0:i===131?2000:1000),offsetMs=i*1000;
    const text=chosen?replaced?'Different source':'Source   within\nAurora':'Other '+i;
    return {id:chosen&&replaced?'replacement':'tie-'+i,sessionId:'native-test',startedAt:at,endAt:at+900,
      offsetMs,kind:'idea',speaker:chosen?'S002':'S001',text,summary:chosen?'Derived from Aurora':'Unrelated '+i,
      topics:chosen?[['Aurora','Dawn']]:[['Studio','Notes']],verified:false,
      words:[{text,start_ms:offsetMs,end_ms:offsetMs+800,speaker:'S002',attribution:'assigned'}]};
  });
}

module.exports=async(browser,pageFor,dir)=>{
  const exact=fixture()[1].text;
  for(const native of [false,true]){
    const page=await pageFor(browser,360,890,native);
    const el=css=>page.locator(css);
    const act=key=>el('[data-act="'+key+'"]').first();
    const click=key=>act(key).click();
    const shot=name=>page.screenshot({path:path.join(dir,name+'.png')});
    const ready=()=>page.waitForSelector(native?'#replay-index[data-state="ready"]':'#topic-history');
    if(native){
      await click('language');
      await page.evaluate(entries=>window.useTieFixture(entries),fixture());
      await click('calendar');
      await page.fill('#date','2026-06-18');
      await el('#picker button').click();
    }else{
      await el('nav [data-act="library"]').click();
      const chooser=page.waitForEvent('filechooser');
      await click('import');
      await (await chooser).setFiles({name:'ties.jsonl',mimeType:'application/jsonl',
        buffer:Buffer.from(fixture().map(row=>JSON.stringify(row)).join('\n'))});
      await page.waitForSelector('.source.file');
    }
    await el('.hub').press('ArrowRight');
    assert.match(await el('#graph-cue').textContent(),/Studio/);
    await el('#bars .filled').first().focus();
    await page.waitForSelector('.scrub');
    assert.equal(await el('.scrub strong').textContent(),'Studio');
    assert.match(await el('.scrub').textContent(),native?/Next scale · Hour/:/טווח הבא · שעה/);
    assert.ok(await el('.scrub').evaluate(e=>e.getBoundingClientRect().left>=0&&e.getBoundingClientRect().right<=innerWidth));
    await el('#bars').evaluate(e=>e.scrollIntoView({block:'center'}));
    if(!native)await shot('density-cue-he');
    await click('replay');await ready();
    const range=el('#replay-range');
    await range.press('End');
    const lane=el('.history-row').filter({hasText:'Aurora'});
    const track=lane.locator('.history-track');
    if(native)await page.evaluate(()=>window.calls.length=0);
    await track.press('Home');
    assert.equal(await el('#preview-text').textContent(),exact);
    assert.equal(await el('#preview-voice').textContent(),'S002');
    assert.equal(await el('#summary-text').textContent(),'Derived from Aurora');
    assert.equal(await el('.root-node.cited .node-label').textContent(),'Aurora');
    assert.equal(await el('.history-row.cited .history-name').textContent(),'Aurora');
    assert.ok(await track.evaluate(e=>e===document.activeElement));
    if(native){
      const queries=await page.evaluate(()=>window.calls.filter(c=>c.action==='query'));
      assert.deepEqual(queries.map(r=>r.limit),[12,1]);
      assert.deepEqual(queries[1].topic,['Aurora']);
      assert.equal(queries[1].to-queries[1].from,1);
    }
    // The selected instant and exact source remain available beside the lane
    // even when the top replay preview is above a phone's viewport.
    const nearby=lane.getByRole('button',{name:native?/Source details.*09:00:01/:/פרטי מקור.*09:00:01/});
    assert.match(await track.getAttribute('aria-describedby'),/history-source/);
    await page.keyboard.press('Tab');
    assert.ok(await nearby.evaluate(b=>b===document.activeElement));
    assert.ok(await nearby.evaluate(b=>b.scrollWidth<=b.clientWidth+1));
    await shot(native?'citation-lane-en':'citation-lane-he');
    await page.keyboard.press('Enter');
    assert.equal(await el('dialog blockquote').first().textContent(),exact);
    await page.keyboard.press('Escape');
    await page.waitForSelector('dialog',{state:'hidden'});
    assert.ok(await nearby.evaluate(b=>b===document.activeElement));
    if(native){
      await page.evaluate(()=>scrollTo(0,0));
      await shot('citation-android-en');
      await click('summaryInspect');
      assert.equal(await el('#review-text').inputValue(),exact);
      await el('dialog .dialog-head [data-act="close"]').click();
    }
    await range.press('=');await ready();
    assert.equal(await el('#preview-text').textContent(),exact,'zoom must retain the citation');
    await click('preview');
    assert.equal(await el('dialog blockquote').first().textContent(),exact);
    if(native){
      await el('dialog .word-details summary').click();
      await click('wordClip');
      assert.equal(await el('.word-context .token-text').textContent(),exact);
      await click('backToWord');
      assert.equal(await el('.selected-word .token-text').textContent(),exact);
    }
    await el('dialog [data-act=focusMinute]').click();
    assert.equal(await el('.source-target blockquote').first().textContent(),exact);
    await click('returnReplay');await ready();
    assert.equal(await el('#preview-text').textContent(),exact);
    if(native){
      await page.evaluate(entries=>window.useTieFixture(entries),fixture(true));
      await ready();
      await page.waitForSelector('#citation-missing');
      assert.equal(await el('.replay-pair').isVisible(),false);
      assert.equal(await el('button#history-source').count(),0);
      assert.equal(await lane.locator('.history-missing').isVisible(),true);
      assert.equal(await el('.root-node.cited').count(),0);
      await track.press('Home');
      assert.equal(await el('#preview-text').textContent(),'Different source','explicit reselection can bind a new source');
      assert.equal(await el('#citation-missing').isVisible(),false);
    }
    await page.close();
  }
  console.log('Bounded exact citation checks passed for 130 simultaneous rows, return, zoom, clip and source replacement.');
};
