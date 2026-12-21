'use strict';
const assert=require('node:assert/strict');
const phrase='  שָׁלוֹם، \u00a0🪐   “טוֹב?”\r\nتمام  ،עוד   \u05b0ב ';
function setup(text){
  const original=window.AtlasNative.call;
  const startedAt=+new Date().setHours(9,0,0,0);
  const first={id:'native-test@1007-26010',sessionId:'native-test',text,speaker:'S001',verified:false,
    attribution:'hypothesis',startedAt,endAt:startedAt+25003,offsetMs:1007,timing:'window',overlap:true,
    revision:0,kind:'note',topics:[['Test','Review']]};
  const rows=[first];
  window.edits=[];
  window.AtlasNative.call=raw=>{
    const request=JSON.parse(raw),current=rows.at(-1);
    function result(fields){return JSON.stringify({ok:true,...fields})}
    if(request.action==='state')return result({...JSON.parse(original(raw)),clipPlayback:!window.legacy});
    if(request.action==='archiveSearch'&&request.mode==='resolve')return result({valid:!window.stale&&
      ['sessionId','id','startedAt','offsetMs','revision'].every(key=>request[key]===current[key])});
    if(request.action==='history')return result({items:rows});
    if(request.action==='review'){
      window.edits.push(request);
      if(request.id!==first.id||request.sessionId!==first.sessionId||request.baseRevision!==current.revision||window.stale)
        return result({ok:false,error:'Revision changed'});
      const changes=request.changes;
      if(Object.keys(changes).join(',')!=='speakerTurns')throw Error('unrelated edit');
      const parts=changes.speakerTurns;
      const item={...current,originalText:first.text,originalSpeaker:first.speaker,revision:current.revision+1,
        attribution:parts.length?'user_turns':'insufficient',speaker:'unknown',speakerTurns:parts.length?parts:undefined};
      rows.push(item);
      return result({item});
    }
    if(request.action==='query')return result({items:[current],more:false,matchedCount:1});
    return original(raw);
  };
  window.atlasEvent({type:'evidence',sessionId:first.sessionId});
}
module.exports=async(browser,pageFor,dir)=>{
  const page=await pageFor(browser,360,780,true);
  const el=s=>page.locator(s);
  const act=name=>el('[data-act="'+name+'"]').first().click();
  const turn=name=>el('[data-turn="'+name+'"]').first();
  const save=()=>el('#review .primary').click();
  const split=phrase.indexOf('“'),cut=el('[data-turn=cut][data-pos="'+split+'"]');
  const edits=()=>page.evaluate(()=>window.edits);
  const mixed=()=>el('.excerpt .spoken-turn blockquote').allTextContents();
  const media=()=>page.evaluate(()=>window.calls.filter(c=>c.action==='play'||c.action==='pausePlayback'));
  const fitting=async()=>assert.ok(await el('dialog').evaluate(d=>d.clientWidth+1>=d.scrollWidth));
  const showWords=async()=>{
    await el('#turn-words').evaluate(e=>e.scrollIntoView({block:'start'}));
    const overlap=await cut.evaluate(e=>document.querySelector('#review-audio').getBoundingClientRect().bottom-e.getBoundingClientRect().top);
    assert.ok(overlap<=1,'selected word hidden under replay controls by '+overlap+'px');
    await fitting();
  };
  await page.evaluate(setup,phrase);
  await el('nav [data-act=transcript]').click();
  await act('review');await turn('begin').press('Enter');
  assert.deepEqual(await el('.turn-word').allTextContents(),['🪐','“טוֹב?”','تمام']);
  await cut.press('Space');
  assert.equal(await cut.getAttribute('aria-pressed'),'true');
  assert.equal((await el('#turn-preview blockquote').allTextContents()).join(''),phrase);
  assert.ok(await el('#review-text').evaluate(e=>e.readOnly));
  assert.ok(await el('#review-speaker').isDisabled());
  const a=el('[data-part="0"]'),b=el('[data-part="1"]');
  await a.fill('א');
  for(const label of ['א','S001','unknown','\u202eX']){
    await b.fill(label);await save();
    assert.equal(await b.getAttribute('aria-invalid'),'true');
  }
  assert.deepEqual(await edits(),[]);
  await b.fill('B <img src=x>');
  await act('reviewPlay');
  assert.deepEqual((await media()).at(-1),{action:'play',id:'native-test',offsetMs:1007,endMs:23007});
  await act('reviewNext');
  assert.equal((await media()).at(-1).action,'pausePlayback');
  await act('reviewPlay');
  assert.deepEqual((await media()).at(-1),{action:'play',id:'native-test',offsetMs:23007,endMs:26010});
  await page.evaluate(()=>{
    Object.defineProperty(document,'hidden',{configurable:true,value:true});
    document.dispatchEvent(new Event('visibilitychange'));
    delete document.hidden;document.dispatchEvent(new Event('visibilitychange'));
  });
  assert.equal((await media()).at(-1).action,'pausePlayback');
  assert.equal(await b.inputValue(),'B <img src=x>');
  await act('reviewPrev');
  await showWords();await page.screenshot({path:dir+'/turns-he.png'});
  await page.evaluate(()=>window.stale=true);
  const count=(await media()).length;
  await act('reviewPlay');
  assert.equal((await media()).length,count,'stale review never starts playback');
  await save();assert.match(await el('dialog .modal-status').textContent(),/Revision changed/);
  assert.equal(await b.inputValue(),'B <img src=x>');
  await page.evaluate(()=>window.stale=false);
  await act('reviewPlay');await save();
  assert.equal((await media()).at(-1).action,'pausePlayback');
  const edit=(await edits()).at(-1);
  assert.deepEqual(edit.changes,{speakerTurns:[{speaker:'א',start:0},{speaker:'B <img src=x>',start:split}]});
  assert.equal(edit.baseRevision,0);
  assert.deepEqual(await mixed(),[phrase.slice(0,split),phrase.slice(split)]);
  assert.equal(await el('.spoken-turn img').count(),0);
  assert.match(await el('.excerpt .meta').textContent(),/מספר קולות.*חפיפה/);
  assert.match(await el('.original .source-label').first().textContent(),/לא מאומתת/);
  await act('history');
  assert.equal(await el('.revision').count(),2);
  assert.equal(await el('.revision').first().locator('blockquote').textContent(),phrase);
  assert.equal((await el('.revision .spoken-turn blockquote').allTextContents()).join(''),phrase);
  await act('close');await act('language');
  await page.setViewportSize({width:320,height:720});
  await act('review');
  await turn('clear').click();
  assert.match(await el('#turn-editor').textContent(),/sets the voice to unknown/);
  await turn('undo').click();
  assert.equal(await b.inputValue(),'B <img src=x>');
  await showWords();await page.screenshot({path:dir+'/turns-en.png'});
  await turn('clear').click();await save();
  assert.deepEqual((await edits()).at(-1).changes,{speakerTurns:[]});
  assert.equal(await el('.excerpt .spoken-turn').count(),0);
  assert.equal(await el('.excerpt blockquote').textContent(),phrase);
  await page.evaluate(()=>{window.legacy=true;window.atlasEvent({type:'changed'})});
  await act('review');
  assert.equal(await el('#review-audio').count(),0,'legacy host cannot fall back to unbounded audio');
  await el('#review-text').fill('Other wording');
  assert.ok(await turn('begin').isDisabled());
  await act('close');
  await page.close();
  console.log('Manual speaker turns passed with UTF-16, RTL punctuation, guarded edits, exact slices and explicit removal.');
};
module.exports.phrase=phrase;
