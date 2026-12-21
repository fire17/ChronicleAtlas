'use strict';
const {strict:assert}=require('node:assert');
const {chromium}=require('playwright');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs'),path=require('node:path'),os=require('node:os');
const {pathToFileURL}=require('node:url');
(async()=>{
  const tmp=fs.mkdtempSync(path.join(os.tmpdir(),'atlas-compare-'));
  const file=s=>path.join(tmp,s);
  const base=file('Atlas.html'),input=file('source.jsonl'),passes=file('other.jsonl'),out=file('Compare.html');
  const browser=await chromium.launch();
  try{
    const clock=Date.UTC(2025,5,20);
    const other=[],rows=[];
    for(let i=0;i<3000;i++){
      const start=i*12000;
      const line=' בכניסה לגינה 21 עצים. </script><script>window.broken=1</script>';
      rows.push({id:'s'+i,sessionId:'sample',startedAt:clock+start,endAt:clock+start+4000,
        offsetMs:start,speaker:'S001',topics:[['גינה']],text:i===0?line:' هل زرت الحديقة؟',overlap:i===1});
      if(i!==12)other.push({sessionId:'sample',start_ms:start,end_ms:start+4200,model:'First comparison',
        text:i===0?' בכניסה לגינה היו 20 עצים.':'هل زرت الحديقة؟'});
      other.push({sessionId:'sample',start_ms:start,end_ms:start+4100,model:'Hebrew',
        text:i===0?' לא ראיתי 21 עצים.':i===5?'בדיקה עצמאית':' هل زرت الحديقة؟'});
    }
    const write=(dest,items)=>fs.writeFileSync(dest,items.map(v=>JSON.stringify(v)).join('\n'));
    write(input,rows);write(passes,other);
    execFileSync('python3',['-B','portable/atlas_html.py',input,base]);
    const run=()=>execFileSync('python3',['-B','portable/variants.py',base,passes,out,'--seconds','12','--force'],{stdio:'pipe'});
    run();
    write(passes,[{...other[0],sessionId:'wrong'}]);assert.throws(run);
    for(const width of [320,390,1440]){
      const page=await browser.newPage({viewport:{width,height:900}});
      const errors=[];
      page.on('pageerror',e=>errors.push(e.message));
      page.on('request',r=>{if(!r.url().startsWith('file:'))errors.push('network')});
      await page.goto(pathToFileURL(out).href);
      assert.equal(await page.locator('article').count(),3);
      assert.equal(await page.locator('article p').first().textContent(),rows[0].text);
      assert.equal(await page.locator('article a').first().getAttribute('href'),'Atlas.html#e-1');
      assert.equal(await page.evaluate(()=>window.broken),undefined);
      assert.equal(await page.locator('.flag').count(),2);
      assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
      await page.screenshot({path:'web-previews/compare-'+width+'.png'});
      await page.locator('[data-filter="overlap"]').click();
      assert.equal(await page.locator('.flag.overlap').count(),1);
      await page.locator('[data-filter="gap"]').click();
      assert.equal(await page.locator('.flag.gap').count(),1);
      await page.locator('[data-filter="all"]').click();
      await page.locator('#find').fill('עצמאית');
      assert.equal(await page.locator('article a').first().getAttribute('href'),'Atlas.html#e-6');
      await page.locator('[data-action="language"]').click();
      assert.equal(await page.locator('html').getAttribute('dir'),'ltr');
      assert.equal(await page.locator('article').count(),3);
      assert.deepEqual(errors,[]);
      await page.close();
    }
    console.log('3,000-window multilingual draft comparison passed');
  } finally {
    await browser.close();fs.rmSync(tmp,{recursive:true,force:true});
  }
})().catch(e=>{console.error(e);process.exitCode=1});
