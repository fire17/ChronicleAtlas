// Synthetic loopback-only fixtures and assertions. Do not print URLs or input contents.
'use strict';
const {strict:assert}=require('node:assert');
const {execFileSync,spawn}=require('node:child_process');
const {createHash}=require('node:crypto');
const {once}=require('node:events');
const fs=require('node:fs');
const http=require('node:http');
const path=require('node:path');
const readline=require('node:readline');

function request(url,{method='GET',headers={},data,route=''}={}){
  return new Promise((resolve,reject)=>{
    const req=http.request(url+route,{method,headers,timeout:10000},res=>{
      const chunks=[];
      res.on('data',chunk=>chunks.push(chunk));
      res.on('end',()=>resolve({code:res.statusCode,headers:res.headers,body:Buffer.concat(chunks)}));
    });
    req.on('error',reject);
    req.on('timeout',()=>req.destroy(Error('request timed out')));
    req.end(data);
  });
}

module.exports=async function review(browser,dir,wav){
  execFileSync('python3',['-B','ci/ui/adts_check.py'],{stdio:'inherit',timeout:30000});
  const src=path.join(dir,'review.jsonl'),snapshot=path.join(dir,'review.html');
  const manifest=path.join(dir,'parts.json'),basename='synthetic-source.wav',audio=path.join(dir,basename);
  const begin=Date.UTC(2026,7,1,7,35,22);
  const sample=Buffer.concat([wav(),Buffer.alloc(30*32000)]);
  sample.writeUInt32LE(sample.length-8,4);
  sample.writeUInt32LE(sample.length-44,40);
  // Whole-second markers let us assert that the source was actually trimmed.
  for(let i=44;i<sample.length;i+=2)sample.writeInt16LE(1000+Math.floor((i-44)/32000),i);
  fs.writeFileSync(audio,sample);
  const part={sessionId:'test',part:1,basename,bytes:sample.length,sha256:createHash('sha256').update(sample).digest('hex')};
  fs.writeFileSync(manifest,JSON.stringify([part]));
  const row={sessionId:'test',part:1,id:'short',partOffsetMs:2200,offsetMs:5200,startedAt:begin,endAt:begin+900,
    text:'synthetic clip',topics:[['Trail']],words:[{text:'synthetic',start_ms:5500,end_ms:5600}]};
  row.words.push(...Array.from({length:31},()=>({text:''})),{text:' clip',start_ms:5630,end_ms:5830});
  const long={...row,id:'long',endAt:begin+28000,words:[{text:row.text}]};
  fs.writeFileSync(src,[row,long].map(r=>JSON.stringify(r)).join('\n'));
  const build=(...args)=>execFileSync('python3',['-B','portable/atlas_html.py',src,snapshot,'--media-manifest',manifest,'--include-words',...args],{stdio:'pipe'});
  const serverArgs=['-B','portable/review_server.py',snapshot,manifest,dir];
  build();
  fs.writeFileSync(manifest,JSON.stringify([{...part,basename:'../outside.wav'}]));
  assert.throws(()=>build('--force'));
  fs.writeFileSync(manifest,JSON.stringify([{...part,basename:'other.wav'}]));
  assert.throws(()=>execFileSync('python3',serverArgs,{stdio:'pipe',timeout:2500}),e=>e.status===1);
  fs.writeFileSync(manifest,JSON.stringify([part]));
  fs.appendFileSync(snapshot,'<script>window.untrustedSnapshotMarker=true</script>\n');
  const checks=path.join(dir,'voices.jsonl.gz');
  execFileSync('python3',['-B','-c',`
from portable.voice_map import signature
import sys,json,gzip
with gzip.open(sys.argv[2],'wt') as stream:
    print(json.dumps(dict(schema='atlas-voice-map/1',voices=['A'],sessionId='test')),file=stream)
    for line in open(sys.argv[1]):
        item=json.loads(line)
        stamps=[[-1,'timing',0,0,0,[]] for w in item['words']]
        print(json.dumps(dict(signature=signature(item),checks=stamps)),file=stream)
`,src,checks]);
  serverArgs.push('--voice-checks',checks);
  const server=spawn('python3',serverArgs,{stdio:['ignore','pipe','pipe']});
  const done=once(server,'exit');
  const lines=readline.createInterface({input:server.stdout});
  let err='',seenHost='';
  server.stderr.on('data',b=>{err+=b});
  const page=await browser.newPage({viewport:{width:390,height:844},timezoneId:'UTC'});
  page.setDefaultTimeout(6000);
  const errors=[];
  page.on('request',r=>{if(!r.url().startsWith('blob:')&&new URL(r.url()).origin!==seenHost)errors.push('non-local request')});
  page.on('pageerror',()=>errors.push('unexpected script error'));
  try{
    const url=await Promise.race([once(lines,'line').then(([line])=>line),done.then(()=>null)]);
    assert.ok(/^http:\/\/127\.0\.0\.1:\d+\/[A-Za-z0-9_-]{43}\/$/.test(url),'per-run loopback URL');
    const {origin}=new URL(url);
    seenHost=origin;
    const html=await request(url);
    assert.equal(html.code,200);
    assert.match(html.headers['content-security-policy'],/connect-src 'self'/);
    assert.match(html.headers['content-security-policy'],/frame-ancestors 'none'/);
    assert.match(html.headers['cache-control'],/no-store/);
    assert.ok(!html.body.includes('untrustedSnapshotMarker'));
    const post=(value,headers={})=>request(url,{method:'POST',route:'clip',
      headers:{Origin:origin,'Content-Type':'application/json',...headers},data:JSON.stringify(value)});
    for(const result of [
      await request(url,{route:'voices',headers:{'Sec-Fetch-Site':'cross-site'}}),
      await request(origin+'/'),await request(origin+'/invalid/'),await request(url,{route:'parts.json'}),
      await request(url,{headers:{Host:'example.invalid'}}),await request(url,{headers:{Origin:'null'}}),
      await request(url,{headers:{'Sec-Fetch-Site':'cross-site'}}),await request(url,{route:'clip'}),
      await post({anchor:1},{Origin:'http://localhost'}),await post({anchor:1},{Host:'localhost'}),
      await post({anchor:1},{'Content-Type':'text/plain'}),await post({anchor:true}),
      await post({anchor:1,word:1}),await post({anchor:1,partOffsetMs:0}),await post({anchor:0}),
      await post({anchor:1,basename}),await post({anchor:1,extra:'A'.repeat(512)}),
      await request(url,{method:'POST',route:'clip',headers:{'Content-Type':'application/json'},data:'{"anchor":1}'})
    ]){
      assert.equal(result.code,404);
      assert.equal(result.body.length,0);
      assert.equal(result.headers['access-control-allow-origin'],undefined);
    }
    const short=await post({anchor:1});
    assert.equal(short.code,200);
    assert.equal(short.headers['content-type'],'audio/wav');
    assert.match(short.headers['cache-control'],/no-store/);
    assert.equal(short.body.length,44+900*32);
    assert.equal(short.body.readInt16LE(44),1002);
    assert.equal(short.body.readInt16LE(short.body.length-2),1003);
    assert.equal((await post({anchor:1,word:0})).body.length,44+500*32);
    assert.equal((await post({anchor:2})).body.length,44+22000*32);
    await page.goto(url+'#e-1');
    await page.waitForSelector('#e-1');
    assert.equal(await page.evaluate(()=>window.untrustedSnapshotMarker),undefined);
    assert.equal(await page.evaluate(()=>localStorage.length),0);
    await page.locator('#e-1 [data-act="localAudio"]').click();
    assert.equal(await page.locator('#local-file').count(),0);
    await page.waitForSelector('audio:visible');
    assert.equal(await page.locator('audio').evaluate(a=>a.duration),.9);
    await page.locator('dialog [data-act="close"]').click();
    await page.locator('#e-1 [data-act="inspect"]').click();
    await page.locator('.word-details summary').click();
    await page.locator('[data-act="wordClip"]').first().click();
    await page.waitForSelector('audio:visible');
    assert.equal(await page.locator('audio').evaluate(a=>a.duration),.5);
    await page.locator('[data-act="backToWord"]').click();
    assert.equal(await page.locator('.selected-word .token-text').textContent(),'synthetic');
    assert.equal(await page.locator('audio').count(),0);
    await page.locator('[data-act="wordPage"]').last().click();
    await page.locator('[data-act="wordClip"]').click();
    await page.waitForSelector('audio:visible');
    await page.keyboard.press('Escape');
    await page.waitForSelector('.selected-word');
    assert.equal(await page.locator('.selected-word .token-text').textContent(),' clip');
    assert.equal(await page.locator('.word-list').getAttribute('start'),'33');
    await page.locator('dialog [data-act="close"]').click();
    await page.goto(url+'voices');
    assert.equal(await page.evaluate(()=>window.untrustedSnapshotMarker),undefined);
    await page.locator('#single').click();
    await page.waitForFunction(()=>document.querySelector('audio')?.duration===.5);
    await page.locator('#excerpt').click();
    await page.waitForFunction(()=>document.querySelector('audio')?.duration===.9);
    await page.locator('#next').click();
    assert.equal(await page.locator('#single,audio').count(),0);
    await page.locator('.source').click();
    await page.waitForSelector('#e-1');
    const copy=path.join(dir,'copy.wav');
    fs.renameSync(audio,copy);
    fs.symlinkSync(copy,audio);
    assert.equal((await post({anchor:1})).code,404);
    fs.unlinkSync(audio);
    fs.writeFileSync(audio,Buffer.alloc(sample.length));
    assert.equal((await post({anchor:1})).code,404);
    fs.writeFileSync(audio,sample);
    assert.equal((await post({anchor:1})).code,200);
    assert.deepEqual(errors,[]);
    assert.equal(err.length,0);
    console.log('Private clip checks passed for controlled source selection, loopback access, duration limits and browser playback.');
  }finally{
    await page.close();
    server.kill('SIGINT');
    await done;
    lines.close();
  }
};
