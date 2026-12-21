'use strict';
// Invented drafts and tones. No microphone, file corpus, outside service or stored audio.
const assert=require('node:assert/strict');
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const {pathToFileURL}=require('node:url');
const path=require('node:path'),fs=require('node:fs'),os=require('node:os');
const py=(...args)=>execFileSync('python3',['-B',...args],{stdio:'pipe'});
const shot=(p,name)=>p.screenshot({path:path.join('web-previews','overlap-'+name+'.png')});
const secret='OMITTED_SYNTHETIC_SENTINEL',sessionId=secret+'-session';
const digest='12345678abcdef00'.repeat(4);
function words(voice,candidates,confidence,flags,...parts){
  return {voice,candidates,confidence,flags,text:parts.map(v=>v[0]).join(''),
    words:parts.map(([text,startMs,endMs,confidence])=>({text,startMs,endMs,confidence}))};
}
function build(dir){
  const at=name=>path.join(dir,name);
  const jsonl=at('generated.jsonl'),manifest=at('parts.json'),snapshot=at('Atlas.html');
  const checks=at('input.json'),output=at('Overlaps.html'),remote=at('host.html');
  const start=Date.UTC(2026,0,1);
  const rows=[[1,0,1000],[1,1000,1000],[1,2000,1000],[1,3500,24000],[2,1000,1000]]
    .map(([part,partOffsetMs,len],i)=>({part,partOffsetMs,sessionId,id:secret+'-'+i,startedAt:start+i*30000,
      endAt:start+i*30000+len,offsetMs:i*30000,text:secret+'-source',speaker:secret,topics:[[secret]]}));
  fs.writeFileSync(jsonl,rows.map(v=>JSON.stringify(v)).join('\n'));
  fs.writeFileSync(manifest,JSON.stringify([1,2].map(part=>({part,sessionId,bytes:123456,basename:secret+part+'.wav',
    sha256:part===1?digest:'e'.repeat(64)}))));
  const first={part:1,sha256:digest.toUpperCase(),startMs:1100,endMs:2550,windowStartMs:850,windowEndMs:2700,
    status:'draft',flags:['model_disagreement'],channels:[
      words(0,[1,0],.68,[],['מרחק',950,1440,.61],[' בין',1500,1720,.58],[' כוכבים',1760,2630,.91]),
      words(-1,[1,2],null,['low_confidence'],['Solar',1170,1680],[' orbit',1870,2430,.44])]};
  const gap={part:1,sha256:digest,startMs:3000,endMs:3500,windowStartMs:2900,windowEndMs:3750,
    status:'abstain',flags:['bleed','duplicate',secret+'-flag'],channels:[
      words(0,[],.39,[],[secret+'-abstained',3200,3420]),words(2,[],.4,[])]};
  const late={...gap,startMs:26000,endMs:26800,windowStartMs:25000,windowEndMs:27000,channels:[],flags:['timing']};
  const hostile={...first,part:2,sha256:'e'.repeat(64),anchors:[5],channels:[
    words(2,[],0,['ambiguous'],['</script><img src=bad onerror="window.injected=1">',1100,1400,0]),
    words(-1,[],null,['missing_speech'])],flags:[]};
  fs.writeFileSync(checks,JSON.stringify({schema:'atlas.overlaps.v1',sessionId,voices:['V01','V02','V03'],items:[first,gap,late,hostile]}));
  py('portable/atlas_html.py',jsonl,snapshot,'--media-manifest',manifest);
  py('portable/overlaps.py',snapshot,checks,output);
  assert.throws(()=>py('portable/overlaps.py',snapshot,checks,output));
  assert.equal(fs.statSync(output).mode&0o077,0);
  const html=fs.readFileSync(output,'utf8');
  assert.ok(html.includes("connect-src 'none'")&&!html.includes('fetch(')&&!html.includes('localStorage'));
  py('-c',[
    'from pathlib import Path',
    'from portable import overlaps as o, review_server as r',
    'import sys,json,copy',
    'src,checks,dest=map(Path,sys.argv[1:])',
    'cfg=json.loads(checks.read_text())',
    'p=o.assemble(src,checks)',
    'assert [[n for n,*_ in i["refs"]] for i in p["items"]]==[[2,3],[],[4],[5]]',
    'assert p["items"][1]["channels"]==[] and "other" in p["items"][1]["flags"]',
    'def reject(x):',
    '    try:o.assemble(src,x)',
    '    except ValueError:pass',
    '    else:raise AssertionError("invalid draft accepted")',
    'reject({**cfg,"sessionId":"foreign-session"})',
    'for path,key,value in [([], "anchors",[2]),([], "part",False),([], "sha256","e"*64),([], "startMs",2600),([], "windowStartMs",951),([], "channels",[]),(["channels",0],"voice",3),(["channels",1],"confidence",True),(["channels",1],"text","mismatch"),(["channels",0],"candidates",[-2]),(["channels",0,"words",0],"endMs",1100),(["channels",0,"words",2],"startMs",2550),(["channels",0,"words",0],"confidence",1.01)]:',
    '    bad=copy.deepcopy(cfg)',
    '    target=bad["items"][0]',
    '    for k in path: target=target[k]',
    '    target[key]=value',
    '    reject(bad)',
    'eligible={n:r.clip_bounds(row) for n,row in enumerate([x for tag,rows in r.records(src) if tag==r.DATA for x in rows],1)}',
    'assert o.assemble(src,cfg,eligible)["items"][2]["refs"][0][3] is None',
    'review=r.Review(src,src.parent/"parts.json",overlap_checks=checks)',
    'chunks,policy=review.overlaps',
    'assert review.select(b\'{"overlap":2}\') == (review.parts[(cfg["sessionId"],"1")],2900,850)',
    'assert review.select(b\'{"overlap":4}\')[0]["part"] == 2',
    'for v in [dict(overlap=1,anchor=2),dict(overlap=1,start=2000),dict(overlap=True),dict(overlap=0),dict(overlap=5),dict(overlap="1")]:',
    '    try:review.select(json.dumps(v).encode())',
    '    except (ValueError,KeyError):pass',
    '    else:raise AssertionError("unexpected range accepted")',
    'long=copy.deepcopy(cfg)',
    'long["items"][1]["windowEndMs"]=24901',
    'assert 2 not in r.Review(src,src.parent/"parts.json",overlap_checks=long).windows',
    'assert "frame-ancestors" in policy',
    'dest.write_bytes(b"".join(chunks))',
    'eligible[2]=eligible[3]',
    'try:o.listening_page(src,cfg,eligible)',
    'except ValueError:pass',
    'else:raise AssertionError("misbound clip accepted")',
  ].join('\n'),snapshot,checks,remote);
  for(const page of [html,fs.readFileSync(remote,'utf8')]){
    assert.ok(!page.includes(secret)&&!page.includes(digest)&&!page.includes(digest.toUpperCase()));
    assert.ok(!page.includes('<img src=bad'));
  }
  return {output,remote};
}
function watch(page){
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  page.on('console',m=>{if(m.type()==='error')errors.push(m.text())});
  page.setDefaultTimeout(6500);
  const el=q=>page.locator(q);
  const geometry=async()=>assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1),'no horizontal clipping');
  return {el,errors,geometry};
}
async function fileReview(browser,f){
  const page=await browser.newPage({viewport:{width:360,height:820}});
  const {el,errors,geometry}=watch(page);
  page.on('request',req=>{if(!req.url().startsWith('file:'))errors.push('unexpected request')});
  await page.goto(pathToFileURL(f.output).href);
  assert.equal(await el('html').getAttribute('dir'),'rtl');
  assert.equal(await el('.source a').count(),2);
  assert.equal(await el('.source a').first().getAttribute('href'),'Atlas.html#e-2');
  assert.equal(await el('.channel').count(),2);
  assert.equal(await el('.tokens').first().textContent(),'מרחק בין כוכבים');
  assert.equal(await el('[data-play],audio,blockquote,q,#permit').count(),0);
  await el('.word').first().click();
  await page.keyboard.press('End');
  assert.equal(await el('.word[aria-pressed=true]').textContent(),' כוכבים');
  assert.match(await el('.inspect').first().textContent(),/00:01.760/);
  assert.equal(await el('.band.active').count(),1);
  await geometry();await shot(page,'360-he');
  await page.click('#language');
  assert.equal(await el('html').getAttribute('dir'),'ltr');
  assert.match(await el('.channel.a').textContent(),/Machine draft · unverified/);
  assert.match(await el('.channel.b').textContent(),/Unknown/);
  await geometry();
  await el('.tokens').last().locator('button').first().focus();
  await page.keyboard.press('ArrowRight');
  assert.equal(await el('.word[aria-pressed=true]').textContent(),' orbit');
  await page.setViewportSize({width:1360,height:980});
  await shot(page,'desktop-en');
  await page.keyboard.press('PageDown');
  assert.equal(await el('.channel,.word,.source').count(),0);
  assert.equal(await el('.abstain').count(),1);
  assert.match(await el('.gap').textContent(),/gap/);
  await page.keyboard.press('PageUp');
  assert.equal(await el('#jump').inputValue(),'0');
  await page.selectOption('#status','abstain');
  assert.equal(await el('#jump option').count(),2);
  await page.selectOption('#flag','timing');
  assert.equal(await el('#jump').inputValue(),'2');
  await page.selectOption('#voice','1');
  assert.equal(await el('.channel,.word,.source,.abstain,#jump').count(),0);
  await page.click('#reset');await page.selectOption('#voice','1');
  assert.equal(await el('#jump option').count(),1);
  await page.click('#reset');await page.selectOption('#part','2');
  assert.equal(await el('#jump').inputValue(),'3');
  assert.equal(await el('.word').count(),1);
  assert.equal(await el('img').count(),0);
  assert.match(await el('.word').textContent(),/<img src=bad/);
  assert.equal(await page.evaluate(()=>!!window.injected),false);
  await page.setViewportSize({width:360,height:760});await geometry();
  await page.click('#language');await geometry();
  assert.ok(await page.evaluate(()=>localStorage.length===0&&sessionStorage.length===0));
  assert.deepEqual(errors,[]);
  await page.close();
}
function tone(ms){
  const bytes=32*ms,wav=Buffer.alloc(44+bytes);
  wav.write('RIFF');wav.writeUInt32LE(36+bytes,4);wav.write('WAVEfmt ',8);wav.writeUInt32LE(16,16);
  wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);wav.writeUInt32LE(16000,24);wav.writeUInt32LE(32000,28);
  wav.writeUInt16LE(2,32);wav.writeUInt16LE(16,34);wav.write('data',36);wav.writeUInt32LE(bytes,40);
  for(let i=0;i<bytes/2;i++)wav.writeInt16LE(Math.round(110*Math.sin(i*Math.PI/25)),44+2*i);
  return wav;
}
async function loopbackReview(browser,f){
  const page=await browser.newPage({viewport:{width:360,height:820}});
  const {el,errors,geometry}=watch(page);
  const base='http://127.0.0.1:31103/synthetic-only/',requests=[];
  let respond,started;
  const pending=new Promise(resolve=>started=resolve);
  const gate=new Promise(resolve=>respond=resolve);
  await page.route('**/*',async route=>{
    const req=route.request();
    if(req.url()===base+'overlaps')return route.fulfill({contentType:'text/html; charset=utf-8',body:fs.readFileSync(f.remote)});
    if(req.url()===base+'clip'&&req.method()==='POST'){
      requests.push(req.postDataJSON());
      if(requests.length===3){started();await gate}
      return route.fulfill({contentType:'audio/wav',body:tone(requests.length===2?50:requests.length===4?850:1000)});
    }
    if(req.url().endsWith('favicon.ico'))return route.fulfill({status:204});
    errors.push('unapproved route');return route.abort();
  });
  await page.goto(base+'overlaps');
  assert.equal(await el('.source a').first().getAttribute('href'),'./#e-2');
  assert.ok(await el('[data-play]').first().isDisabled());
  await page.check('#permit');assert.equal(requests.length,0);
  await el('[data-play="2"]').click();
  await page.waitForFunction(()=>document.querySelector('audio')?.currentTime>0);
  assert.deepEqual(requests,[{anchor:2}]);
  await geometry();await shot(page,'source-360-he');
  await page.uncheck('#permit');
  assert.equal(await el('audio').count(),0);
  await page.click('#language');await page.check('#permit');
  await el('[data-play]').last().click();
  await page.waitForFunction(()=>document.querySelector('#notice').textContent.includes('incomplete'));
  assert.equal(await el('audio').count(),0);
  await el('[data-play="2"]').click();await pending;
  await page.selectOption('#jump','2');respond();
  assert.equal(await el('#permit,[data-play]').count(),2);
  assert.match(await el('.source').last().textContent(),/outside available clip/);
  await page.selectOption('#jump','1');
  assert.equal(await el('audio,.source a').count(),0);
  await el('[data-play="0"]').click();
  await page.waitForFunction(()=>document.querySelector('audio')?.currentTime>0);
  await page.uncheck('#permit');
  assert.equal(await el('audio').count(),0);
  assert.deepEqual(requests,[{anchor:2},{anchor:3},{anchor:2},{overlap:2}]);
  assert.deepEqual(errors,[]);
  await page.close();
}
(async()=>{
  fs.mkdirSync('web-previews',{recursive:true});
  const dir=fs.mkdtempSync(path.join(process.env.RUNNER_TEMP||os.tmpdir(),'atlas-overlap-'));
  const browser=await chromium.launch();
  try{
    const fixture=build(dir);
    await fileReview(browser,fixture);await loopbackReview(browser,fixture);
    console.log('Synthetic overlap checks passed for draft isolation, interval matching, digest, consent and original playback.');
  }finally{await browser.close();fs.rmSync(dir,{recursive:true,force:true})}
})().catch(error=>{console.error(error);process.exitCode=1});
