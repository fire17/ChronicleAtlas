// All plaintext fixtures and standalone pages live only in the disposable CI temp directory.
const { strict:assert }=require('node:assert');
const { execFileSync }=require('node:child_process');
const { createHash }=require('node:crypto');
const fs=require('node:fs');
const path=require('node:path');
const os=require('node:os');
const { pathToFileURL }=require('node:url');

function wav(){
  const b=Buffer.alloc(32044);
  b.write('RIFF');b.writeUInt32LE(b.length-8,4);
  b.write('WAVEfmt ',8);b.writeUInt32LE(16,16);
  b.writeUInt16LE(1,20);b.writeUInt16LE(1,22);
  b.writeUInt32LE(16000,24);b.writeUInt32LE(32000,28);
  b.writeUInt16LE(2,32);b.writeUInt16LE(16,34);
  b.write('data',36);b.writeUInt32LE(32000,40);
  return b;
}
module.exports=async browser=>{
  const dir=fs.mkdtempSync(path.join(process.env.RUNNER_TEMP||os.tmpdir(),'atlas-check-'));
  const jsonl=path.join(dir,'fixture.jsonl'),html=path.join(dir,'fixture.html'),manifest=path.join(dir,'manifest.json');
  const begin=Date.UTC(2026,5,18,9,0,0),page=await browser.newPage({viewport:{width:390,height:844},timezoneId:'UTC'});
  page.setDefaultTimeout(12000);
  const errors=[];
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  page.on('pageerror',e=>errors.push(e.message));
  page.on('request',r=>{if(!/^(file|blob):/.test(r.url()))errors.push('unexpected request')});
  const click=key=>page.locator('[data-act="'+key+'"]').first().click();
  const text='  </script><script>window.untrusted=1</script>\r\n& "<voice>" ☁  ';
  const data=wav(),sha256=createHash('sha256').update(data).digest('hex');
  const n=50000;
  try {
    fs.writeFileSync(manifest,JSON.stringify([{sessionId:'session-0',part:1,basename:'example.wav',bytes:data.length,sha256}]));
    const fd=fs.openSync(jsonl,'wx');
    for(let i=0;i<n;i++){
      const day=Math.floor(i/1000),start=begin+day*86400000+(i%1000)*3000;
      const row={id:'example-'+i,sessionId:'session-'+day,startedAt:start,endAt:start+1500,
        text:i===0?text:('Voice line '+i+' '+'synthetic sample '.repeat(23)),summary:'An interpretation',
        offsetMs:(i%1000)*3000,part:1,partOffsetMs:160,speaker:'S001',revision:0,verified:false,
        topics:[['Work','Design'],['Field','Waves'],['Group '+i%117,'Facet '+i%11]],project:'Project '+i%10,kind:i%4===0?'action':'note',
        relevance:.55,excludedMetadata:'never-embed-this-field'
      };
      if(i===0){
        row.timing='zipformer-emission-estimate-v1';
        row.candidates=['S001','S002'];
        row.words=[{text:' <unsafe>&',speaker:'unknown',start_ms:0,end_ms:180,probability:.5,candidates:['S001','S002'],
          attribution:'overlap',overlap_ms:21,private_vector:'never-embed-this-field'}];
      }
      if(i===1)row.timing='whisper-dtw-base-v1';
      if(i===2)row.timing='window';
      fs.writeSync(fd,JSON.stringify(row)+'\n');
    }
    fs.closeSync(fd);
    const inputBytes=fs.statSync(jsonl).size;
    assert.ok(inputBytes<45*1024*1024);
    const run=(...args)=>execFileSync('python3',['-B','portable/atlas_html.py',jsonl,html,...args],{stdio:'pipe'});
    const before=Date.now();
    run('--pivot',String(begin),'--media-manifest',manifest,'--include-words');
    const built=Date.now();
    assert.throws(()=>run(),/output exists/,'never overwrite by default');
    assert.equal(fs.statSync(html).mode&0o077,0);
    const htmlBytes=fs.readFileSync(html);
    assert.ok(!htmlBytes.includes('never-embed-this-field'));
    for(const mode of ['whisper-dtw-base-v1','window','zipformer-emission-estimate-v1'])
      assert.ok(htmlBytes.includes('"timing":"'+mode+'"'),'preserve timing tag '+mode);
    assert.ok(!htmlBytes.includes('src="https:'));
    const uri=pathToFileURL(html).href;
    await page.goto(uri,{timeout:45000});
    await page.waitForSelector('#dial');
    const opened=Date.now();
    assert.equal(await page.locator('.total').textContent(),'1000');
    assert.equal(await page.locator('[data-act="record"]').count(),0);
    assert.equal(await page.locator('[data-act="review"]').count(),0);
    assert.equal(await page.locator('[data-act="import"]').count(),0);
    await click('language');
    await click('allTime');
    assert.equal(await page.locator('.total').textContent(),'50000');
    const replayStart=Date.now();
    await click('replay');
    assert.equal(await page.locator('.history-row').count(),6);
    assert.equal(await page.locator('#bars').count(),0);
    assert.match(await page.locator('#summary-state').textContent(),/Derived summary/);
    await click('summaryInspect');
    assert.equal(await page.locator('dialog .inspect-summary p').textContent(),'An interpretation');
    await page.locator('dialog .dialog-head [data-act="close"]').click();
    const seekStart=Date.now();
    for(let i=0;i<6;i++)await page.locator('#replay-range').press(i%2?'Home':'End');
    console.log(JSON.stringify({projectionRows:n,indexAndPreviewMs:seekStart-replayStart,sixFullRangeSeeksMs:Date.now()-seekStart}));
    assert.equal(await page.locator('.total').textContent(),'1');
    await click('preview');
    assert.equal(await page.locator('dialog blockquote').textContent(),text);
    assert.match(await page.locator('dialog .word-estimate').textContent(),/estimated from model token emissions/);
    await page.locator('.word-details summary').click();
    assert.match(await page.locator('.word-details').textContent(),/Aligned words differ from the original/);
    assert.equal(await page.locator('.token-text').textContent(),' <unsafe>&');
    assert.equal(await page.locator('unsafe').count(),0);
    await page.locator('dialog .anchor').click();
    await page.waitForSelector('#e-1');
    await click('returnReplay');
    assert.equal(await page.locator('.total').textContent(),'1');
    await page.locator('#replay-range').press('End');
    assert.equal(await page.locator('.total').textContent(),'50000');
    await click('endReplay');
    await click('tree');
    await page.locator('[data-act="treeNext"]').click();
    assert.match(await page.locator('.tree').textContent(),/51–100 \/ 119/);
    await click('tree');
    await click('actions');assert.equal(await page.locator('.reading-head bdi').textContent(),'12500');
    await click('prefs');assert.equal(await page.locator('.index-row').count(),10);
    await click('projectView');assert.equal(await page.locator('.total').textContent(),'5000');
    await click('library');assert.equal(await page.locator('.index-row').count(),50);
    await click('dayView');assert.equal(await page.locator('.total').textContent(),'1000');
    await click('daily');
    assert.equal(await page.locator('.daily-stat.pending bdi').textContent(),'1000');
    assert.equal(await page.locator('[data-act="review"]').count(),0);
    await page.locator('nav [data-act="transcript"]').click();
    await click('search');await page.fill('#search-input','Voice line 47523 ');
    await page.locator('#search button').click();
    assert.equal(await page.locator('.excerpt').count(),1);
    await page.goto(uri+'#e-2');await page.waitForSelector('#e-2');
    await page.goto(uri+'#e-1');
    await page.waitForSelector('#e-1');
    assert.equal(await page.locator('#e-1 blockquote').textContent(),text);
    assert.equal(await page.evaluate(()=>window.untrusted),undefined);
    assert.equal(await page.evaluate(()=>window.localStorage.length),0);
    await page.locator('#e-1 [data-act="localAudio"]').click();
    await page.setInputFiles('#local-file',{name:'example.wav',mimeType:'audio/wav',buffer:Buffer.alloc(data.length)});
    await page.waitForFunction(()=>document.querySelector('#media-status')?.textContent.includes('mismatch'));
    assert.equal(await page.locator('audio').getAttribute('src'),null);
    await page.setInputFiles('#local-file',{name:'example.wav',mimeType:'audio/wav',buffer:data});
    await page.waitForSelector('audio:visible');
    assert.match(await page.locator('audio').getAttribute('src'),/^blob:/);
    await page.locator('dialog [data-act="close"]').click();
    assert.equal(await page.locator('audio').count(),0);
    console.log(JSON.stringify({syntheticRows:n,inputBytes,htmlBytes:htmlBytes.length,buildMs:built-before,openMs:opened-built,interactionMs:Date.now()-opened}));
    // Verify a second export without media support and no writable viewer controls.
    fs.writeFileSync(jsonl,JSON.stringify({id:'x',sessionId:'y',text:'safe',topics:[['A']],startedAt:begin,
      words:[{text:'private-word-marker'}],candidates:['private-candidate-marker']})+'\n');
    run('--force');
    await page.goto('about:blank');await page.goto(uri+'#e-1');
    await page.waitForSelector('#e-1');
    assert.equal(await page.locator('#e-1 blockquote').textContent(),'safe');
    assert.ok(!fs.readFileSync(html).includes('private-word-marker'));
    assert.ok(!fs.readFileSync(html).includes('private-candidate-marker'));
    assert.equal(await page.locator('input[type=file],audio,[data-act="localAudio"]').count(),0);
    for(const timing of ['untrusted-timing-marker',{type:'window'},7]){
      fs.writeFileSync(jsonl,JSON.stringify({id:'x',sessionId:'y',text:'safe',topics:[['A']],startedAt:begin,timing})+'\n');
      assert.throws(()=>run('--force'),e=>/invalid evidence record/.test(e.message)&&!e.message.includes('untrusted-timing-marker'));
    }
    fs.writeFileSync(jsonl,'{"malformed":"sensitive-sentinel"}');
    assert.throws(()=>run('--force'),e=>/invalid evidence record/.test(e.message)&&!e.message.includes('sensitive-sentinel'));
    assert.ok(fs.readFileSync(html).includes('safe'));
    // Manual boundaries attach to the exact text independently of model words.
    const phrase=require('./turns.cjs').phrase,at=phrase.indexOf('“');
    const row={id:'x',sessionId:'y',text:phrase,speaker:'unknown',attribution:'user_turns',startedAt:begin,
      topics:[['A']],speakerTurns:[{start:0,speaker:'א'},{start:at,speaker:'B <img src=x>'}]};
    const write=r=>fs.writeFileSync(jsonl,JSON.stringify(r)+'\n');
    write(row);run('--force');
    await page.goto('about:blank');await page.goto(uri+'#e-1');
    await page.waitForSelector('#e-1 .spoken-turn');
    assert.deepEqual(await page.locator('#e-1 .spoken-turn blockquote').allTextContents(),[phrase.slice(0,at),phrase.slice(at)]);
    assert.equal(await page.locator('#e-1 img').count(),0);
    await page.locator('nav [data-act=voices]').click();
    assert.equal(await page.locator('#v-pick').count(),0);
    assert.match(await page.locator('#v-current').textContent(),/הקטע מחולק/);
    for(const change of [
      {start:phrase.indexOf('🪐')+1},{start:phrase.indexOf('،עוד')},{start:phrase.indexOf('\u05b0ב')},
      {start:at+1},{start:'9'},{speaker:'unknown'},{speaker:'א'},{speaker:'S001'},
      {speaker:'\u202egap'},{extra:'untrusted-label-field'}
    ]){
      write({...row,speakerTurns:[row.speakerTurns[0],{...row.speakerTurns[1],...change}]});
      assert.throws(()=>run('--force'),e=>/invalid evidence record/.test(e.message)&&!e.message.includes('untrusted-label-field'));
    }
    assert.deepEqual(errors,[]);
    await require('./review.cjs')(browser,dir,wav);
    await require('./voices.cjs')(browser,dir);
  }finally{
    await page.close();
    fs.rmSync(dir,{recursive:true,force:true});
  }
};
