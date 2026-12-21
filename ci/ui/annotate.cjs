'use strict';
// Disposable generated tones only. No microphone, external server or actual speech.
const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {createHash}=require('node:crypto');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {pathToFileURL}=require('node:url');

const py=(...args)=>execFileSync('python3',['-B',...args],{stdio:'pipe'});
const synthetic='NONDIALOGUE_SYNTHETIC_SENTINEL';
const shot=(page,name)=>page.screenshot({path:path.join('web-previews','annotation-'+name+'.png')});
function tone(duration){
  const rate=16000,n=duration*16,bytes=n*2,wav=Buffer.alloc(44+bytes);
  wav.write('RIFF',0);wav.writeUInt32LE(36+bytes,4);wav.write('WAVEfmt ',8);wav.writeUInt32LE(16,16);
  wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);wav.writeUInt32LE(rate,24);wav.writeUInt32LE(rate*2,28);
  wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);wav.write('data',36);wav.writeUInt32LE(bytes,40);
  for(let i=0;i<n;i++){
    // Leave the first second blank. The first requested anchor is the second second.
    const hz=220+110*Math.floor(i/rate)%660;
    wav.writeInt16LE(i<rate?0:Math.round(6000*Math.sin(hz*2*Math.PI*i/rate)*Math.sin(5*Math.PI*i/rate)),44+2*i);
  }
  return wav;
}
function build(dir){
  const location=name=>path.join(dir,name),wav=tone(27000),audio=location(synthetic+'.wav');
  fs.writeFileSync(audio,wav);
  const evidence=location('generated.jsonl'),manifest=location('parts.json'),snapshot=location('Atlas.html');
  const plan=location('plan.json'),app=location('Annotate.html'),remote=location('loopback.html');
  const sessionId=synthetic+'-session',begin=Date.UTC(2026,0,1,12);
  const rows=[0,1000,2500].map((start,i)=>({sessionId,id:synthetic+'-'+i,offsetMs:start,startedAt:begin+start,
    endAt:begin+start+(i===2?23500:1000),part:1,partOffsetMs:start,revision:i,
    text:synthetic+'</script>',summary:synthetic,speaker:synthetic,topics:[[synthetic]],model:synthetic}));
  fs.writeFileSync(evidence,rows.map(r=>JSON.stringify(r)).join('\n'));
  fs.writeFileSync(manifest,JSON.stringify([{sessionId,part:1,basename:path.basename(audio),bytes:wav.length,
    sha256:createHash('sha256').update(wav).digest('hex')}]));
  fs.writeFileSync(plan,JSON.stringify({schema:'atlas.annotation_plan.v1',anchors:[2,1,3]}));
  py('portable/atlas_html.py',evidence,snapshot,'--media-manifest',manifest);
  py('portable/annotate.py',snapshot,plan,app);
  assert.throws(()=>py('portable/annotate.py',snapshot,plan,app));
  assert.equal(fs.statSync(app).mode&0o077,0);
  const html=fs.readFileSync(app,'utf8');
  assert.ok(!html.includes(synthetic)&&!html.includes('fetch(')&&!html.includes('localStorage'));
  assert.ok(html.includes("connect-src 'none'"));
  py('-c',[
    'from pathlib import Path',
    'from portable import annotate as a',
    'from portable import review_server as r',
    'import sys,json',
    'snap,plan,dest=map(Path,sys.argv[1:])',
    'p=a.assemble(snap,plan)',
    'assert [s["anchor"] for s in p["samples"]]==[2,1,3]',
    'assert p["samples"][2]["durationMs"]==22000',
    'cfg=json.loads(plan.read_text())',
    'for ids in ([0],[False],[1,1],[4],[],[1]*201):',
    '    try:a.assemble(snap,{**cfg,"anchors":ids})',
    '    except ValueError:pass',
    '    else:raise AssertionError("invalid plan accepted")',
    'assert p["setSignature"]!=a.assemble(snap,{**cfg,"anchors":[1,2,3]})["setSignature"]',
    'eligible={i:r.clip_bounds(row) for i,row in enumerate([x for tag,rows in r.records(snap) if tag==r.DATA for x in rows],1)}',
    'pieces,policy=a.listening_page(snap,plan,eligible)',
    'assert "frame-ancestors" in policy',
    'dest.write_bytes(b"".join(pieces))',
    'del eligible[1]',
    'try:a.listening_page(snap,plan,eligible)',
    'except ValueError:pass',
    'else:raise AssertionError("unbound clip accepted")'
  ].join('\n'),snapshot,plan,remote);
  assert.ok(!fs.readFileSync(remote,'utf8').includes(synthetic));
  return {dir,wav,audio,snapshot,plan,app,remote};
}
function controls(page){
  const el=s=>page.locator(s);
  const key=(a,v)=>el('[data-act="'+a+'"]'+(v==null?'':'[data-value="'+v+'"]'));
  const click=(a,v)=>key(a,v).click();
  const begin=async()=>{
    assert.ok(await key('begin').isDisabled());
    await page.check('#permission');await click('begin');
  };
  return {el,key,click,begin};
}
function observe(page){
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  page.setDefaultTimeout(6500);
  return errors;
}
async function fileReview(browser,f){
  const page=await browser.newPage({viewport:{width:360,height:800},acceptDownloads:true});
  const errors=observe(page),downloads=[];
  page.on('request',req=>{if(!/^(file|blob):/.test(req.url()))errors.push('unexpected external request')});
  page.on('download',d=>downloads.push(d));
  const {el,key,click,begin}=controls(page);
  const geometry=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'no horizontal clipping');
  const upload=async(action,file)=>{
    const chosen=page.waitForEvent('filechooser');
    await click(action);await (await chosen).setFiles(file);
  };
  const confidence=value=>page.selectOption('#confidence',String(value));
  await page.goto(pathToFileURL(f.app).href);
  assert.equal(await el('html').getAttribute('dir'),'rtl');
  await shot(page,'gate-he');await begin();await geometry();
  assert.equal(await el('.voice').count(),0,'no preselected roster');
  assert.equal(await el('.flag[aria-pressed="true"]').count(),0,'no suggested attributes');
  assert.ok(await key('save').isDisabled());
  await click('language');
  const wrong=Buffer.from(f.wav);wrong[wrong.length-1]^=1;
  await upload('load',{name:'wrong.wav',mimeType:'audio/wav',buffer:wrong});
  await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('mismatch'));
  assert.ok(await key('play').isDisabled());
  await upload('load',f.audio);await page.waitForSelector('#play:enabled');
  assert.ok(await page.evaluate(()=>{
    const canvas=document.querySelector('#wave'),data=canvas.getContext('2d').getImageData(0,0,canvas.width,canvas.height).data;
    let count=0;for(let i=0;i<data.length;i+=4)if(data[i]===155&&data[i+1]===224&&data[i+2]===208)count++;
    return count>5000;
  }),'waveform must come from the second, non-silent source interval');
  await click('play');await page.waitForFunction(()=>Number(document.querySelector('#playhead').value)>0);
  await page.locator('#playhead').press('Home');
  await click('add');await click('add');await click('flag','remote');
  await page.fill('#endMs','325');await confidence(.9);
  assert.equal(await el('.voice[aria-pressed="true"]').count(),2);
  await click('next');assert.equal(await el('#sample').inputValue(),'0','dirty edit retained');
  await click('language');await geometry();await shot(page,'360-he');
  await click('language');
  await page.setViewportSize({width:1360,height:920});
  await shot(page,'desktop-en');await page.keyboard.press('Control+Enter');
  assert.equal(await el('.ledger .span').count(),1);
  await click('edit',0);await page.fill('#endMs','345');await click('save');
  await page.fill('#startMs','340');await click('flag','unknown');await click('flag','uncertain');
  await page.fill('#endMs','603');await confidence(.75);assert.ok(await key('save').isDisabled());
  await page.fill('#startMs','345');await click('save');
  await click('flag','nonSpeech');await confidence(1);await click('save');
  assert.equal(await el('.ledger .gap').count(),0);
  await click('add');await click('discard');await click('manage');
  assert.ok(await key('retire','V01').isDisabled());
  await click('retire','V03');await click('close');
  await click('next');assert.ok(await key('play').isDisabled());
  await click('skip');assert.equal(await el('#sample').inputValue(),'2');
  await click('load');await page.waitForSelector('#play:enabled');
  await page.locator('#playhead').press('Home');await page.keyboard.press('ArrowRight');await page.keyboard.press('BracketRight');
  assert.equal(await el('#endMs').inputValue(),'1');
  await page.fill('#endMs','22000');
  await click('voice','V01');await click('flag','unknown');await confidence(.5);await click('save');
  await click('export');assert.equal(downloads.length,0);
  const event=page.waitForEvent('download');await click('download');
  const draft=await (await event).path();
  const bytes=fs.readFileSync(draft,'utf8');assert.ok(!bytes.includes(synthetic));
  const data=JSON.parse(bytes);
  assert.deepEqual(data.roster,['V01','V02']);
  assert.deepEqual(data.samples.map(s=>s.status),['saved','skipped','partial']);
  assert.deepEqual(data.samples[0].spans[0],{startMs:0,endMs:345,voices:['V01','V02'],unknown:false,remote:true,uncertain:false,nonSpeech:false,confidence:.9});
  assert.equal(data.samples[0].spans[1].uncertain,true);
  assert.equal(data.samples[0].spans[2].nonSpeech,true);
  assert.deepEqual(data.samples[1].uncovered,[{startMs:0,endMs:1000}]);
  assert.deepEqual(data.samples[2].uncovered,[{startMs:22000,endMs:23500}]);
  py('-c',[
    'from portable import annotate as a',
    'import sys,json,copy',
    'p=a.assemble(sys.argv[1],sys.argv[2])',
    'd=a.validate_export(p,sys.argv[3])',
    'for field,value in [("endMs",999),("startMs",False),("voices",["V16"]),("confidence",2),("nonSpeech",True)]:',
    '    bad=copy.deepcopy(d)',
    '    bad["samples"][0]["spans"][0][field]=value',
    '    try:a.validate_export(p,bad)',
    '    except ValueError:pass',
    '    else:raise AssertionError("invalid interval accepted")'
  ].join('\n'),f.snapshot,f.plan,draft);
  for(const mutate of [d=>d.setSignature='x',d=>d.samples[1].signature='y',d=>d.samples[0].anchor=1,
    d=>d.samples[0].spans[1].startMs=30,d=>d.samples[2].uncovered=[],d=>d.roster[0]='foreign label']){
    const broken=JSON.parse(bytes);mutate(broken);
    await upload('resume',{name:'invalid.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify(broken))});
    await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('Invalid file'));
    assert.equal(await el('dialog[open]').count(),0);
    assert.equal(await el('#sample').inputValue(),'2');
  }
  await click('reset');await click('clear');await begin();
  await upload('resume',draft);await page.waitForSelector('dialog[open]');
  assert.equal(await el('.voice').count(),0,'resume requires explicit confirmation');
  await click('replace');
  assert.equal(await el('#sample').inputValue(),'2');
  assert.equal(await el('.voice').count(),2);
  assert.ok(await key('play').isDisabled(),'no audio restored from labels');
  await page.selectOption('#sample','0');assert.equal(await el('.ledger .span').count(),3);
  await click('edit',1);await click('delete');await click('remove');assert.equal(await el('.ledger .gap').count(),1);
  assert.ok(await page.evaluate(()=>localStorage.length===0&&sessionStorage.length===0));
  assert.equal(downloads.length,1);assert.deepEqual(errors,[]);
  await page.close();
}
async function loopbackReview(browser,f){
  const page=await browser.newPage({viewport:{width:360,height:800}});
  const errors=observe(page),requests=[];
  const base='http://127.0.0.1:31103/synthetic-only/';
  // Fulfil every route from memory. No listening server or outside request.
  await page.route('**/*',route=>{
    const req=route.request();
    if(req.url()===base+'annotate')return route.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync(f.remote)});
    if(req.url()===base+'clip'&&req.method()==='POST'){
      requests.push(req.postDataJSON());
      return route.fulfill({contentType:'audio/wav',body:tone(1000)});
    }
    if(req.url().endsWith('favicon.ico'))return route.fulfill({status:204});
    errors.push('unapproved route');return route.abort();
  });
  await page.goto(base+'annotate');
  const {click,begin,key}=controls(page);
  assert.equal(requests.length,0);await begin();assert.equal(requests.length,0);
  await click('load');await page.waitForSelector('#play:enabled');
  assert.deepEqual(requests,[{anchor:2}]);
  await click('next');assert.ok(await key('play').isDisabled());
  await click('next');await click('load');
  await page.waitForFunction(()=>document.querySelector('#notice').textContent.length>0);
  assert.ok(await key('play').isDisabled(),'reject short media returned for a longer sample');
  assert.deepEqual(requests,[{anchor:2},{anchor:3}]);
  assert.deepEqual(errors,[]);await page.close();
}
(async()=>{
  fs.mkdirSync('web-previews',{recursive:true});
  const dir=fs.mkdtempSync(path.join(process.env.RUNNER_TEMP||os.tmpdir(),'atlas-label-'));
  const browser=await chromium.launch();
  try{
    const fixture=build(dir);
    await fileReview(browser,fixture);await loopbackReview(browser,fixture);
    console.log('Blind annotation, source and resume checks passed with synthetic tones and no user media.');
  }finally{await browser.close();fs.rmSync(dir,{recursive:true,force:true})}
})().catch(error=>{console.error(error);process.exitCode=1});
