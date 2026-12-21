'use strict';
const {strict:assert}=require('node:assert');
const {execFileSync}=require('node:child_process');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
const fs=require('node:fs');

module.exports=async function voices(browser,dir){
  const source=path.join(dir,'test-voices.jsonl'),html=path.join(dir,'VoiceAtlas.html');
  const rows=50000,begin=Date.UTC(2026,5,18,9,0,0);
  const row=i=>{
    const start=begin+i*1000+(i>=5?7000:0);
    return {sessionId:'test-first',id:String(i),startedAt:start,endAt:start+800,
      speaker:i%2?'S004':'S005',text:'Synthetic line '+i,topics:[['Journey','Birdwatching']]};
  };
  const fixture=[
    {...row(0),speaker:'S001',words:[{text:'Synthetic line 0',speaker:'S001',probability:.92,cross_check:'agree'}]},
    {...row(1),speaker:'S001'},
    {...row(2),speaker:'unknown',revision:3,confidence:.92,overlap:true,candidates:['S001','S002'],primary_speaker:'S001',
      words:[{text:'Synthetic line 2',speaker:'unknown',overlap_ms:310,candidates:['S001','S002'],cross_check:'disagree',
        primary_speaker:'S001',secondary_speaker:'S002',probability:.52,private_vector:'never-include-this'}]},
    {...row(3),speaker:'S002'},
    {...row(4),speaker:'S001'},
    {...row(5),speaker:'S001'},
    {...row(6),speaker:undefined,candidates:['S002']},
    {...row(7),speaker:'S003'},
    {...row(8),speaker:'S003',id:'7'}
  ];
  const f=fs.openSync(source,'wx');
  for(let i=0;i<rows;i++)fs.writeSync(f,JSON.stringify(fixture[i]||row(i))+'\n');
  fs.writeSync(f,JSON.stringify({...row(1),sessionId:'test-second',speaker:'S001',text:'Other recording',startedAt:begin+86400000,endAt:begin+86401000})+'\n');
  fs.closeSync(f);
  execFileSync('python3',['-B','portable/atlas_html.py',source,html,'--include-words'],{stdio:'pipe'});
  assert.equal(fs.readFileSync(html).includes('never-include-this'),false);
  const page=await browser.newPage({viewport:{width:1440,height:1050},timezoneId:'UTC'});
  page.setDefaultTimeout(9000);
  const errors=[],downloads=[];
  const el=s=>page.locator(s);
  const act=k=>el('[data-vact="'+k+'"]').click();
  const count=()=>el('#v-count').textContent();
  const select=(id,label)=>el('#v-'+id).selectOption({label});
  const mode=v=>el('#v-mode').selectOption(v);
  const shot=name=>page.screenshot({path:path.join('web-previews','voices-'+name+'.png')});
  const safe=async(width,height)=>{
    await page.setViewportSize({width,height});
    const geometry=await page.evaluate(()=>{
      const header=[...document.querySelectorAll('header button')],nav=document.querySelector('nav').getBoundingClientRect();
      const session=document.querySelector('#v-session');
      return {wideSession:session.clientWidth>=document.querySelector('.v-controls').clientWidth-4,
        scroll:document.documentElement.scrollWidth,collision:header.some(item=>{
        const b=item.getBoundingClientRect();
        return b.left<nav.right&&b.right>nav.left&&b.top<nav.bottom&&b.bottom>nav.top;
      })};
    });
    assert.ok(geometry.scroll<=width+1,'voices view overflow at '+width);
    if(width<=560)assert.ok(geometry.wideSession,'recording selector needs the full row at '+width);
    assert.equal(geometry.collision,false,'header collision at '+width);
  };
  page.on('request',r=>{if(!r.url().startsWith('file:')&&!r.url().startsWith('blob:'))errors.push('non-local request')});
  page.on('download',d=>downloads.push(d));
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  try{
    await page.goto(pathToFileURL(html).href);
    const started=Date.now();
    await el('nav [data-act="voices"]').click();
    assert.equal(await count(),'1 / 50000');
    const opened=Date.now();
    await el('.v-queue').focus();
    await page.keyboard.press('End');assert.equal(await count(),'50000 / 50000');
    await page.keyboard.press('Home');assert.equal(await count(),'1 / 50000');
    await page.keyboard.press('ArrowDown');assert.equal(await count(),'2 / 50000');
    await page.keyboard.press('ArrowUp');assert.equal(await count(),'1 / 50000');
    console.log(JSON.stringify({queueRows:rows,voiceOpenMs:opened-started,queueMovesMs:Date.now()-opened}));
    const keyboard=async()=>{
      const focused=async selector=>assert.ok(await page.evaluate(s=>document.activeElement.matches(s),selector),'focus on '+selector);
      await el('.skip[data-value="v-current"]').press('Enter');
      await focused('.v-queue');
      await page.keyboard.press('Enter');
      await page.waitForSelector('dialog .source-label');
      await page.keyboard.press('Escape');
      await page.waitForSelector('dialog',{state:'hidden'});
      await focused('.v-queue');
      assert.equal(await el('.v-bin[tabindex="0"]').count(),1);
      await el('.v-bin[tabindex="0"]').press('End');
      assert.ok(await el('.v-bin:enabled').last().evaluate(e=>e===document.activeElement));
      await page.keyboard.press('Home');
      assert.ok(await el('.v-bin:enabled').first().evaluate(e=>e===document.activeElement));
      await page.keyboard.press('Enter');await focused('.v-bin[aria-pressed="true"]');
      await page.keyboard.press('Enter');await focused('.v-bin[aria-pressed="false"]');
    };
    await keyboard();
    await select('first','S001');
    assert.equal(await count(),'1 / 5');
    await select('second','S002');
    assert.equal(await count(),'1 / 7');
    await mode('possible');
    assert.equal(await count(),'1 / 2');
    await page.evaluate(()=>scrollTo(0,0));
    await shot('desktop-he');
    for(const w of [1051,768,390,320])await safe(w,840);
    await safe(390,844);
    await shot('mobile-he');
    await el('[data-act="language"]').click();
    await keyboard();
    await page.evaluate(()=>scrollTo(0,0));
    assert.match(await el('.v-compare-wrap').textContent(),/Excerpts with both labels, including candidates · 1/);
    assert.match(await el('.v-totals').textContent(),/1 below 65%/);
    assert.match(await el('.v-who').textContent(),/Models disagree/);
    assert.match(await el('.v-when').textContent(),/02\.000 – 09:00:02\.800/);
    assert.equal(await el('#v-manual').isVisible(),false);
    assert.match(await el('.v-candidates').textContent(),/S001.*S002/);
    await mode('asr');assert.equal(await count(),'1 / 1');
    await mode('conflict');assert.equal(await count(),'1 / 1');
    await mode('overlap');assert.equal(await count(),'1 / 1');
    await el('[data-act="inspect"]').click();
    assert.match(await el('dialog').textContent(),/Synthetic line 2/);
    await el('dialog [data-act="close"]').click();
    await el('#v-pick').selectOption('1');
    assert.equal(downloads.length,0);
    await act('stage');
    assert.equal(await el('.v-who strong').textContent(),'Unassigned');
    assert.match(await el('.v-staged').textContent(),/S001/);
    await mode('possible');
    await act('next');
    await el('#v-pick').selectOption('-');
    assert.equal(await el('#v-manual').isVisible(),true);
    await el('#v-new').fill('\u202einvalid');
    assert.equal(await el('[data-vact="stage"]').isDisabled(),true);
    await el('#v-new').fill('B-2');
    await act('stage');
    await mode('repeat');assert.equal(await count(),'1 / 2');
    await el('[data-vact="run"][data-v="1"]').click();
    assert.match(await el('.v-when').textContent(),/#e-2/);
    await act('stage');
    await mode('draft');assert.equal(await count(),'1 / 3');
    await el('.v-queue').evaluate(q=>q.scrollIntoView());
    await shot('queue-en');
    await act('preview');
    await el('.v-preview').waitFor();
    assert.equal(downloads.length,0);
    assert.equal(await el('.v-preview>div').count(),3);
    const download=page.waitForEvent('download');
    await act('save');
    const file=await download,chunks=[];
    for await(const chunk of await file.createReadStream())chunks.push(chunk);
    const json=JSON.parse(Buffer.concat(chunks).toString('utf8'));
    const expected=(id,speaker,decision,expectedSpeaker,revision=0)=>({sessionId:'test-first',id:String(id),baseRevision:revision,
      startedAt:row(id).startedAt,expectedSpeaker,speaker,decision});
    assert.deepEqual(json,{schema:'atlas.speaker_patch.v1',changes:[
      expected(2,'S001','correct','unknown',3),expected(6,'B-2','correct',null),expected(1,'S001','confirm','S001')
    ]});
    assert.equal(await page.evaluate(()=>localStorage.length),0);
    await act('discard');await act('discard-all');
    assert.equal(await count(),'0 / 0');
    await mode('all');
    await el('#v-second').selectOption('');
    await select('first','S003');
    assert.equal(await el('[data-vact="stage"]').count(),0,'duplicate source IDs cannot be patched');
    await el('#v-session').selectOption('1');
    assert.equal(await count(),'1 / 1');
    assert.match(await el('.v-queue blockquote').textContent(),/Other recording/);
    assert.equal(await el('#v-first option').count(),2);
    await el('.v-bin:enabled').first().click();
    assert.equal(await el('.v-bin[aria-pressed="true"]').count(),1);
    await el('nav [data-act="map"]').click();
    assert.equal(await el('#voices').count(),0);
    assert.deepEqual(errors,[]);
    console.log('Speaker queue, run boundaries, model counters, source isolation and guarded draft export checks passed.');
  }finally{await page.close()}
};
