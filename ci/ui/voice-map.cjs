'use strict';
const {strict:assert}=require('node:assert');
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {pathToFileURL}=require('node:url');
(async()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'atlas-voices-'));
  const file=s=>path.join(tmp,s);
  const browser=await chromium.launch();
  try{
    execFileSync('python3',['-B','-c',String.raw`
from portable.voice_map import signature,build
from portable.atlas_html import build as snapshot
from pathlib import Path
import json,sys
folder=Path(sys.argv[1])
def line(x):return json.dumps(x,ensure_ascii=False)+'\n'
check=folder/'checks.jsonl'
text=folder/'source.jsonl'
src=folder/'Atlas.html'
with check.open('w') as ctl,text.open('w') as out:
    ctl.write(line(dict(schema='atlas-voice-map/1',voices=['A','B'],sessionId='s')))
    for i in range(12000):
        t=i*4000
        checks=[[0,'consistent',22,0,22,[0]],[1,'additional',22,0,22,[1]],[-2,'overlap',10,6,22,[0,1]],
                [-1,'conflict',5,0,22,[0,1]],[-1,'weak',5,0,22,[]]]
        words=[dict(text=s,speaker='A' if j==0 else 'unknown',start_ms=t+j*400,end_ms=t+j*400+220) for j,s in
               enumerate([' שלום',' יחד',' نبدأ',' שוב',' היום' if i else ' </script><script>window.broken=1</script>'])]
        row=dict(sessionId='s',id=str(i),text=''.join(w['text'] for w in words),offsetMs=t,
                 startedAt=1735000000000+t,endAt=1735000002000+t,topics=[],words=words)
        out.write(line(row));ctl.write(line(dict(signature=signature(row),checks=checks)))
snapshot(text,src,include_words=True)
build(src,check,folder/'Voices.html')
bad=folder/'bad'
bad.write_text(check.read_text().replace('signature": "', 'signature": "x',1))
try: build(src,bad,folder/'invalid.html')
except ValueError: pass
else: raise AssertionError
`,tmp]);
    for(const width of [320,390,1440]){
      const page=await browser.newPage({viewport:{width,height:900}});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push('network')});
      await page.goto(pathToFileURL(file('Voices.html')).href+'#word-3');
      assert.equal(await page.evaluate(()=>window.broken),undefined);
      assert.equal(await page.locator('.reason').textContent(),'חשד לחפיפה');
      assert.equal(await page.locator('.source').getAttribute('href'),'Atlas.html#e-1');
      assert.equal(await page.locator('.token[aria-current="true"]').textContent(),' نبدأ');
      assert.equal(await page.locator('.here p').textContent(),' שלום יחד نبدأ שוב </script><script>window.broken=1</script>');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      await page.screenshot({path:'web-previews/voices-'+width+'.png',fullPage:true});
      await page.locator('#filter').selectOption('3');
      assert.equal(await page.locator('.reason').textContent(),'מחלוקת');
      await page.locator('#next').click();
      assert.equal(await page.locator('.source').getAttribute('href'),'Atlas.html#e-2');
      await page.locator('#language').click();
      assert.equal(await page.locator('.reason').textContent(),'Conflict');
      await page.locator('[data-span="60000"]').click();
      await page.locator('[data-bar="0"]').click();
      assert.equal(await page.locator('.reason').textContent(),'Corroborated');
      await page.locator('#find').fill('nothing here');
      assert.equal(await page.locator('.source').count(),0);
      await page.locator('#reset').click();
      assert.equal(await page.locator('.source').count(),1);
      await page.locator('#scrub').focus();
      await page.keyboard.press('End');
      assert.equal(await page.locator('.source').getAttribute('href'),'Atlas.html#e-12000');
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      assert.deepEqual(errors,[]);
      await page.close();
    }
    console.log('60,000-token synthetic voice map, timing, filtering, source binding and language checks passed');
  } finally {
    await browser.close();fs.rmSync(tmp,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});
